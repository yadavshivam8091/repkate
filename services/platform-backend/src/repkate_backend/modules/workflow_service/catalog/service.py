"""Ordered validation over the hand-curated capability catalog."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from typing import Any

from repkate_backend.core.base import BaseService

from .connection_contracts import supports_connection_contract
from .entry import CapabilityCatalogEntry
from .exceptions import CapabilityCatalogDeployCheckError
from .execution import CapabilityExecutionDefinition
from .mapping import (
    MappingValidationResult,
    WorkflowMappingValidator,
    catalog_capability_ref,
    format_mapping_errors,
)
from .ports import CapabilityCatalogRepositoryPort
from .schemas import CapabilityShortlist, PlannerCapability

#: category -> the provider-ref prefix a connection is recorded under. Mirrors
#: `capabilities/projection.py::_REF_PREFIX`; categories absent here (logic,
#: transform, human) never need a user connection.
_CONNECTION_REF_PREFIX = {"connector": "connector_ref", "browser": "portal_ref"}

#: `connection` values meaning "nothing for the user to connect".
_NO_USER_CONNECTION = frozenset({"none"})

#: provider-ref prefix -> (requirement kind, logical-ref prefix). The inverse of
#: `capabilities/connections.py::provider_ref_for`.
_PROVIDER_REF_KINDS = {
    "connector_ref": ("credential", "credential_ref"),
    "portal_ref": ("profile", "profile_ref"),
}

_CONNECTOR_PATTERNS = (
    re.compile(r"\b(?:using|via|through|on)\s+(?:the\s+)?([a-z0-9_-]+)\b"),
    re.compile(r"\b([a-z0-9_-]+)\s+(?:connector|integration)\b"),
)


def _connection_requirement(provider_ref: str) -> dict[str, Any] | None:
    """A `WorkflowRequirement`-shaped entry for a provider that must be connected."""
    prefix, _, slug = provider_ref.partition(":")
    mapped = _PROVIDER_REF_KINDS.get(prefix)
    if mapped is None or not slug:
        return None
    kind, ref_prefix = mapped
    return {
        "ref": f"{ref_prefix}:{slug}",
        "kind": kind,
        "provider_ref": provider_ref,
        "required": True,
        # A connection the workflow needs to run must exist before it goes live.
        "resolve_at": "provision",
    }


def _composer_eligible(entry: CapabilityCatalogEntry) -> bool:
    """Whether the composer may offer this capability as a candidate.

    The generic backend engine executes the connection contract published by
    ``repkate-core``. A connector is excluded only when that contract is absent or
    invalid, never because a provider-specific backend handler is missing.
    """
    return supports_connection_contract(
        category=entry.category,
        connection=entry.connection,
        connection_spec=entry.connection_spec,
    )


@dataclass(frozen=True, slots=True)
class DeployCheckResult:
    """The shared map.v1 validation result for a deploy attempt."""

    errors: list[Any]

    @property
    def allowed(self) -> bool:
        return not self.errors


#: Curated tiers, best first — the tie-breaker when two providers match equally.
_TIER_ORDER = {"f1": 0, "f2": 1, "f3": 2, "f4": 3}

#: What people type -> the curated category they mean. Users ask for a
#: "message" or a "notification"; the catalog files those under
#: "Communication", which no amount of string matching connects.
_CATEGORY_SYNONYMS = {
    "message": "communication",
    "messaging": "communication",
    "notification": "communication",
    "notify": "communication",
    "alert": "communication",
    "chat": "communication",
    "dm": "communication",
    "sms": "communication",
    "mail": "email",
    "inbox": "email",
    "sheet": "productivity",
    "sheets": "productivity",
    "spreadsheet": "productivity",
    "doc": "productivity",
    "document": "productivity",
}


class CapabilityCatalogService(BaseService):
    """Serves the composer's capability discovery, validation, and deploy-check."""

    def __init__(
        self,
        repository: CapabilityCatalogRepositoryPort,
        *,
        mapping_validator: WorkflowMappingValidator | None = None,
    ) -> None:
        self._repository = repository
        self._mapping_validator = mapping_validator or WorkflowMappingValidator()

    async def search_providers(self, query: str, *, limit: int = 12) -> list[dict[str, Any]]:
        """Ranked provider summaries — the FIRST level of two-level discovery.

        Scores the curated CATEGORY as well as name/display/description, then
        breaks ties by featured tier. Without the category, a generic word
        ranked by spelling: "email" returned `elastic_email`, `emailit`,
        `emailoctopus` — every provider with the word in its name — while GMAIL
        did not appear at all, because "gmail" simply does not contain "email".
        The model then offered the user whatever that produced.

        Returns [] when nothing matches (the honest "we don't support that"
        signal). Never used to hide actions: level two (`provider_actions`)
        always returns the provider's full list.
        """
        providers = await self._repository.list_providers()
        tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 1]
        if not tokens:
            return []

        def score(provider: dict[str, Any]) -> int:
            name = str(provider["provider"]).lower()
            name_words = set(name.split("_"))
            display = str(provider["display_name"]).lower().split()
            description = str(provider["description"]).lower()
            # "Email", "Communication", "Productivity" — the curated grouping.
            category_words = set(
                re.findall(r"[a-z0-9]+", str(provider.get("display_category", "")).lower())
            )
            total = 0
            for token in tokens:
                if token == name or token in name_words:
                    total += 4
                elif token in display:
                    total += 3
                elif token in name:
                    total += 2
                elif token in description:
                    total += 1
                # ADDITIVE, and deliberately small: belonging to the family the
                # user named is a hint, not a match. Scored as a match it made
                # every Productivity app answer "spreadsheet" — Canva and Figma
                # outranked Google Sheets. Its real job is to let Gmail place at
                # all for "email", which it otherwise scores zero for.
                if _CATEGORY_SYNONYMS.get(token, token) in category_words:
                    total += 2
            return total

        ranked = sorted(
            ((score(provider), provider) for provider in providers),
            key=lambda pair: (
                -pair[0],
                # Curated tier decides equal matches, so the answer a user
                # expects (Gmail, Slack) leads its category.
                _TIER_ORDER.get(str(pair[1].get("featured_tier") or ""), 9),
                pair[1]["provider"],
            ),
        )
        return [provider for points, provider in ranked if points > 0][:limit]

    #: The curated grouping the catalog gives third-party model vendors
    #: (OpenAI, Mistral, TextCortex, …). Platform judgement capabilities are
    #: `agent.*` and sit under "AI Agents", so the two never collide.
    MODEL_VENDOR_CATEGORY = "AI / ML"

    async def model_vendor_providers(self) -> frozenset[str]:
        """Connector providers that are third-party model vendors, by the
        catalog's own grouping — never a hand-kept list of slugs (live, a
        list missed `textcortex_ai` the first time it was tried)."""
        providers = await self._repository.list_providers()
        return frozenset(
            str(p["provider"]) for p in providers
            if str(p.get("display_category") or "") == self.MODEL_VENDOR_CATEGORY
        )

    async def provider_actions(self, provider: str) -> list[CapabilityCatalogEntry]:
        """EVERY eligible action of one provider, triggers first — the second
        level of discovery. Small by construction (one app's actions), so
        nothing is ranked and nothing can hide."""
        slug = provider.strip().lower()
        entries = await self._catalog_entries()
        mine = [entry for entry in entries if entry.provider.lower() == slug]
        return sorted(mine, key=lambda entry: (entry.type != "trigger", entry.action))

    async def get_action(self, capability_ref: str) -> CapabilityCatalogEntry | None:
        """One catalog row by ref, schemas included. Backs the capability detail
        view; `list_actions` would load the whole catalog to answer the same
        question."""
        return await self._repository.get_action(capability_ref)

    async def get_execution_definition(
        self, capability_ref: str, version: str
    ) -> CapabilityExecutionDefinition | None:
        raw = await self._repository.get_execution_definition(capability_ref, version)
        if raw is None:
            return None
        definition = CapabilityExecutionDefinition.model_validate(raw)
        return definition if definition.enabled else None

    async def upsert_execution_definition(
        self, definition: CapabilityExecutionDefinition
    ) -> CapabilityExecutionDefinition:
        raw = await self._repository.upsert_execution_definition(definition)
        return CapabilityExecutionDefinition.model_validate(raw)

    async def shortlist(self, query: str, *, limit: int = 200) -> CapabilityShortlist:
        """Return every eligible default capability; the composer LLM decides which fits.

        Retrieval narrows by SAFETY only (is_default, publishes a real connection
        contract — see ``_composer_eligible``), never by guessed relevance. A
        keyword/name-matching filter used to live here and silently hid real,
        connected capabilities whenever a request's exact wording didn't score high
        enough against a connector's name or action verb — e.g. "send a Slack
        message" could score Slack at zero while an unrelated connector scored
        positive, so the composer would either fail outright or quietly build the
        wrong step, with no way for the LLM to know the right capability existed at
        all.

        That "hand over everything" premise held when the catalog was dozens of
        entries. It is now thousands, so the limit truncates — and because the
        order is alphabetical, an untruncated list would stop long before the
        letter S. Naming a provider therefore NARROWS to it before the cut;
        without that, "send a message using slack" returned 200 ActiveCampaign
        capabilities and no Slack, and the composer would rightly conclude Slack
        does not exist. Narrowing still only ever happens on an explicit provider
        mention — never on guessed relevance, which is the failure this method
        was written to avoid.

        Ordering is a stable, name-neutral sort (provider, then action) — not a
        best-guess ranking — purely so results are reproducible.
        """
        bounded_limit = max(1, min(limit, 200))
        entries = await self._catalog_entries()
        requested = _requested_connector(query)
        providers = {entry.provider.lower() for entry in entries}
        if requested is not None and requested not in providers:
            alternatives = _nearest(entries, requested, limit=5)
            return CapabilityShortlist(
                entries=[],
                catalog_entries=[],
                capability_gap=(
                    f"No supported default capability is available for connector {requested!r}."
                ),
                alternatives=[catalog_capability_ref(entry) for entry in alternatives],
            )

        if requested is not None:
            entries = [entry for entry in entries if entry.provider.lower() == requested]
        else:
            # Bare provider mentions narrow too: "post the subject to Slack" names
            # Slack as plainly as "using slack" does, and without this the
            # alphabetical cut below stops long before the letter S — the search
            # then "proves" Slack doesn't exist. Whole-token match against REAL
            # provider names only ("google sheets" → google_sheets); never fuzzy
            # scoring, which is the failure this method was written to avoid.
            tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
            named = {p for p in providers if tokens.issuperset(p.split("_"))}
            if named:
                entries = [entry for entry in entries if entry.provider.lower() in named]

        matches = sorted(entries, key=lambda entry: (entry.provider, entry.action))[:bounded_limit]
        if not matches:
            return CapabilityShortlist(
                entries=[],
                catalog_entries=[],
                capability_gap="No supported default capabilities are configured for this account.",
                alternatives=[],
            )
        return CapabilityShortlist(
            entries=[PlannerCapability.from_catalog_entry(entry) for entry in matches],
            catalog_entries=matches,
        )

    async def validate_workflow(
        self,
        workflow: dict[str, Any],
        *,
        catalog_entries: list[CapabilityCatalogEntry] | None = None,
    ) -> MappingValidationResult:
        if catalog_entries is None:
            # The validator only builds a ref → schemas lookup, so the document's
            # own refs are the whole of what it can consult. A ref that is not in
            # the catalog is absent either way, so the error it produces is the
            # same as it was when this loaded everything.
            catalog_entries = await self._catalog_entries(refs=_document_refs(workflow))
        return self._mapping_validator.validate(workflow, catalog_entries)

    async def connection_requirements_for(self, capability_refs: set[str]) -> list[dict[str, Any]]:
        """The connection requirements these capabilities imply, as manifest entries.

        THE one derivation of "what must be connected for this workflow to run".
        Both callers use it and neither reimplements it: the save path stamps the
        result into `workflow_json["requirements"]`, and readiness feeds it through
        the same manifest parser it uses for a document that declares its own.

        Capabilities needing no user connection (logic, transform, human, and
        connectors whose `connection` is `none`) yield nothing.
        """
        if not capability_refs:
            return []
        entries = await self._catalog_entries(enabled_only=False, refs=capability_refs)
        by_ref = {entry.capability_ref: entry for entry in entries}
        provider_refs: set[str] = set()
        for ref in capability_refs:
            entry = by_ref.get(ref)
            if entry is None:
                continue
            prefix = _CONNECTION_REF_PREFIX.get(entry.category)
            if prefix is None or entry.connection in _NO_USER_CONNECTION:
                continue
            provider_refs.add(f"{prefix}:{entry.provider}")
        return [
            requirement
            for provider_ref in sorted(provider_refs)
            if (requirement := _connection_requirement(provider_ref)) is not None
        ]

    async def output_fields_for(self, capability_refs: set[str]) -> dict[str, dict[str, str]]:
        """`capability_ref -> {field: json type}`, from each capability's output schema.

        What a step produces is catalog fact, so the save path stamps it rather than
        asking the author for it.
        """
        if not capability_refs:
            return {}
        entries = await self._catalog_entries(enabled_only=False, refs=capability_refs)
        by_ref = {entry.capability_ref: entry for entry in entries}
        fields: dict[str, dict[str, str]] = {}
        for ref in capability_refs:
            entry = by_ref.get(ref)
            properties = (entry.output_schema or {}).get("properties") if entry else None
            if not isinstance(properties, dict):
                continue
            shape = {
                name: spec["type"]
                for name, spec in properties.items()
                if isinstance(spec, dict) and isinstance(spec.get("type"), str)
            }
            if shape:
                fields[ref] = shape
        return fields

    async def capability_versions_for(self, capability_refs: set[str]) -> dict[str, str]:
        """Return the current catalog version for each requested capability."""
        if not capability_refs:
            return {}
        entries = await self._catalog_entries(enabled_only=False, refs=capability_refs)
        versions: dict[str, str] = {}
        for entry in entries:
            if entry.capability_ref not in capability_refs or not entry.is_default:
                continue
            current = versions.get(entry.capability_ref)
            if current is None or int(entry.version) > int(current):
                versions[entry.capability_ref] = entry.version
        return versions

    async def connection_catalog(self, connector: str) -> tuple[str, dict[str, Any] | None]:
        """Return the primary connect contract published for a connector."""
        found = await self._repository.get_provider_connection(connector)
        if found is None:
            raise LookupError(f"Connector {connector!r} is not in the capability catalog")
        return found

    async def deploy_check(self, workflow: dict[str, Any]) -> DeployCheckResult:
        """Validate a workflow against every enabled catalog entry.

        Unlike authoring-time `validate_workflow`, deploy does not filter to
        composer-eligible entries — a capability disabled from the picker (no
        supported connection contract yet) can still have been deployed before
        that restriction existed, and a deploy-check must judge what's actually
        enabled, not what the composer would currently offer.
        """
        entries = await self._catalog_entries(enabled_only=True, eligible_only=False)
        result = await self.validate_workflow(workflow, catalog_entries=entries)
        return DeployCheckResult(errors=result.errors)

    async def schema_property(
        self, workflow: dict[str, Any], *, op_id: str, field: str
    ) -> dict[str, Any]:
        """The input-schema property behind a step parameter — the source of the
        QUESTION a user is asked about it.

        Shared so the save path and the publish gate ask the same thing: they
        find the same blank at different moments and must not word it
        differently. Empty when it cannot be resolved; the caller then falls
        back to generic wording rather than showing validator prose.
        """
        ref = ""
        for node in [*(workflow.get("steps") or []), *(workflow.get("triggers") or [])]:
            if isinstance(node, dict) and node.get("id") == op_id:
                ref = str(node.get("capabilityRef") or node.get("capability_ref") or "")
                break
        if not ref:
            return {}
        entry = await self.get_action(ref)
        if entry is None:
            return {}
        properties = (entry.input_schema or {}).get("properties") or {}
        prop = properties.get(field)
        return prop if isinstance(prop, dict) else {}

    async def require_deployable(self, workflow: dict[str, Any]) -> None:
        result = await self.deploy_check(workflow)
        if result.allowed:
            return
        raise CapabilityCatalogDeployCheckError(
            "workflow deploy-check failed:\n" + format_mapping_errors(result.errors),
            details={"errors": [asdict(error) for error in result.errors]},
        )

    async def _catalog_entries(
        self,
        *,
        enabled_only: bool = True,
        eligible_only: bool | None = None,
        refs: set[str] | None = None,
    ) -> list[CapabilityCatalogEntry]:
        """Catalog entries. Pass `refs` whenever the caller knows which
        capabilities it needs — discovery (search, shortlists) genuinely wants
        everything; the save path wants five rows and used to load 7,700."""
        entries = await self._repository.list_actions(enabled_only=enabled_only, refs=refs)
        if eligible_only is None:
            eligible_only = enabled_only
        if eligible_only:
            entries = [entry for entry in entries if _composer_eligible(entry)]
        return entries


def _requested_connector(query: str) -> str | None:
    lowered = query.lower()
    for pattern in _CONNECTOR_PATTERNS:
        match = pattern.search(lowered)
        if match is not None:
            return match.group(1)
    return None


def _nearest(
    entries: list[CapabilityCatalogEntry], query: str, *, limit: int
) -> list[CapabilityCatalogEntry]:
    lowered = query.lower()

    def searchable(entry: CapabilityCatalogEntry) -> str:
        return f"{entry.provider} {entry.action} {entry.description} {' '.join(entry.tags)}".lower()

    return sorted(
        entries,
        key=lambda entry: (
            -SequenceMatcher(None, lowered, searchable(entry)).ratio(),
            catalog_capability_ref(entry),
        ),
    )[:limit]


def _document_refs(raw: dict[str, Any]) -> set[str]:
    """Every capability a document names — steps, their substeps, and triggers.

    This is the whole of what the validator can consult, because it only builds a
    `ref -> schemas` lookup. Triggers are included deliberately: a document whose
    trigger were missing from that view would validate differently depending on
    how the entries had been loaded, which is exactly the kind of difference that
    turns into a bug nobody can reproduce.
    """
    refs: set[str] = set()

    def take(node: Any) -> None:
        if not isinstance(node, dict):
            return
        ref = node.get("capabilityRef") or node.get("capability_ref")
        if isinstance(ref, str) and ref:
            refs.add(ref)

    for node in raw.get("steps") or []:
        take(node)
        if isinstance(node, dict):
            for sub in node.get("substeps") or []:
                take(sub)
    for node in raw.get("triggers") or []:
        take(node)
    return refs
