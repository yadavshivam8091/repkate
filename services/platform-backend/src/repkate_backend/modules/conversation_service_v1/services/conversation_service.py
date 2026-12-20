"""ConversationService — service layer for API operations."""

from __future__ import annotations

from typing import Any

from pydantic_ai.messages import ModelMessagesTypeAdapter

from repkate_backend.common.ids import new_id
from repkate_backend.common.pagination import Page, PageParams
from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.workflow_service.kinds import resolve_row_kind

from ..agents.contract import TargetAgent
from ..agents.ports import WorkflowPort
from ..agents.toolbox.capability_tools import provider_of
from ..chat_engine import interactions
from ..chat_engine.adapters import kind as kind_adapter
from ..chat_engine.agent_history import compact_history
from ..chat_engine.orchestrator import Orchestrator
from ..exceptions import SessionNotFoundError
from ..models import Message, MessageRole, MessageSourceKind, Session, SessionScope
from ..repository import ConversationRepository
from ..runtime.context import AgentContext, ToolPorts
from ..runtime.state import ClaimedTurn, ConversationState
from ..schemas import MessageOut, SessionCreate
from ..subjects import resolve as resolve_subject
from .paging import page_backward


class _CapabilityAdapter:
    """CapabilityPort over the capability catalog — the same rows
    `validate_workflow` checks against, so a discovered ref always validates.

    Two-level discovery over the ref tree ({category}.{provider}.{action}):
    search the 799 providers, then list ONE provider's actions, then fetch the
    1-3 chosen refs' schemas. Replaces the shortlist-based search whose
    alphabetical truncation made discovery a lottery (live probe run_probe_1:
    six queries, six pages of ActiveCampaign)."""

    def __init__(self, catalog_service: Any, account_id: str) -> None:
        self._catalog = catalog_service
        self._account_id = account_id

    async def search_providers(self, query: str) -> list[dict[str, Any]]:
        if self._catalog is None:
            return []
        # Model vendors never surface to the authors: judgement is `agent.*`.
        vendor = getattr(self._catalog, "MODEL_VENDOR_CATEGORY", "AI / ML")
        return [
            hit for hit in await self._catalog.search_providers(query)
            if str(hit.get("display_category") or "") != vendor
        ]

    async def _model_vendors(self) -> frozenset[str]:
        # Tolerant of a catalog double without the lookup (tests, partial wiring).
        lookup = getattr(self._catalog, "model_vendor_providers", None)
        return await lookup() if lookup is not None else frozenset()

    async def is_model_vendor_ref(self, capability_ref: str) -> bool:
        """Does this ref belong to a third-party model vendor? The apply
        tool's guard; catalog-owned grouping, never a slug list."""
        provider = provider_of(capability_ref)
        if not provider or self._catalog is None:
            return False
        return provider in await self._model_vendors()

    async def list_actions(self, provider: str) -> list[dict[str, Any]]:
        """Compact rows only — schemas ride `capability_details`, so a
        50-action provider doesn't dump 50 JSON Schemas into the context.

        Raw-HTTP escape hatches (`capability_class == "http"`: custom_api_call
        and friends) are filtered OUT: the model kept reaching for them to
        paper over a provider that lacks the real action — live it built a
        Shopify plan on `custom_api_call` and asked the USER for a REST URL.
        A provider without the needed action must surface as "not supported",
        never as a raw API call. Power users still see these in the picker;
        only the model's discovery hides them.
        """
        if self._catalog is None or provider in await self._model_vendors():
            return []
        entries = await self._catalog.provider_actions(provider)
        return [
            {
                "capability_ref": entry.capability_ref,
                "type": entry.type,
                "display_name": entry.display_name,
                "description": entry.description,
                "required_inputs": (entry.input_schema or {}).get("required", []),
            }
            for entry in entries
            if getattr(entry, "capability_class", None) != "http"
        ]

    async def capability_details(self, capability_ref: str) -> dict[str, Any]:
        if self._catalog is None:
            return {"available": False, "capability_ref": capability_ref}
        entry = await self._catalog.get_action(capability_ref)
        if entry is None:
            return {"available": False, "capability_ref": capability_ref}
        return {
            "available": True,
            "capability_ref": entry.capability_ref,
            "type": entry.type,
            "display_name": entry.display_name,
            "description": entry.description,
            "input_schema": entry.input_schema,
            "output_schema": entry.output_schema,
        }


class ConversationService:

    #: Class-level so instances built with `__new__` (tests standing the service
    #: up around one method) still answer it. `_turn_kind` reads None as "nobody
    #: can decide" and falls back to `_resolve_kind`.
    kind_classifier: Any = None
    #: Same reason: app-scope collaborators degrade to "no app" when unset.
    _app_repository: Any = None
    _app_service: Any = None

    def __init__(
        self,
        repository: ConversationRepository,
        *,
        intent_agent: TargetAgent | None = None,
        kind_classifier: Any = None,
        orchestrator: Orchestrator | None = None,
        catalog_service: Any = None,
        workflow_port: WorkflowPort | None = None,
        app_repository: Any = None,
        app_service: Any = None,
    ) -> None:
        self._repo = repository
        self.intent_agent = intent_agent
        # Decides `workflow` vs `agent_workflow` on the first authoring turn.
        # None in tests that never reach that branch — `_turn_kind` falls back.
        self.kind_classifier = kind_classifier
        self.orchestrator = orchestrator
        self._catalog_service = catalog_service
        # The workflow read/save port the authoring tools call through. Built once
        # (stateless, account_id passed per call) — no per-turn wrapper needed.
        self._workflow_port = workflow_port
        # Zero-arg callable returning the WorkflowAppRepository — a callable
        # because workflow_app_service registers AFTER this module, so the
        # repository does not exist yet when this service is assembled.
        self._app_repository = app_repository
        # Same lazy shape, for the WorkflowAppService: app-scoped turns attach
        # approved pieces through it (add_section / create_app).
        self._app_service = app_service

    # ── API 2: GET /sessions ──

    async def list_sessions(self, user_id: str, account_id: str) -> list[Session]:
        return await self._repo.list_sessions(user_id, account_id)

    # ── GET /sessions/app/{app_id}/workflow-sessions ──

    async def list_app_workflow_sessions(
        self, user_id: str, account_id: str, app_id: str
    ) -> list[Session]:
        """Open workflow-scoped sessions BELONGING to this app — the client's
        dedupe query: resume one of these instead of spawning a twin for the
        same "set this up" entry. There is no stable blank-piece id in the
        model (a section always has a workflow), so the open sessions ARE the
        in-flight set."""
        return await self._repo.list_app_workflow_sessions(account_id, user_id, app_id)

    # ── API 3: POST /sessions ──

    async def create_session(
        self, user_id: str, account_id: str, data: SessionCreate
    ) -> Session:
        session_row = Session(
            id=new_id("session"),
            account_id=account_id,
            user_id=user_id,
            scope=data.scope,
            title=data.title or "New Workflow",
            origin_template_id=data.origin_template_id,
            # An app session carries one because the session IS that app's chat.
            # A workflow session may carry one because it BELONGS to an app: the
            # piece it composes attaches back to that app on save (the bridge).
            # Whether a scope can carry one is its subject's fact.
            app_id=(data.app_id if resolve_subject(data.scope).carries_app_id else None),
        )
        return await self._repo.create_session(session_row)

    # ── API 4: GET /sessions/{id} ──

    async def get_session(self, user_id: str, account_id: str, session_id: str) -> Session:
        session = await self._repo.get_session(session_id, account_id, user_id)
        if session is None:
            raise SessionNotFoundError(f"Conversation session '{session_id}' not found")
        return session

    # ── API 5: GET /sessions/{id}/messages ──

    async def list_messages(
        self,
        user_id: str,
        account_id: str,
        session_id: str,
        *,
        page_params: PageParams,
    ) -> Page[MessageOut]:
        await self.get_session(user_id, account_id, session_id)
        limit = page_params.limit
        rows = await self._repo.list_messages(
            session_id,
            account_id,
            user_id,
            limit=limit + 1,  # + 1 probes whether OLDER messages exist
            cursor=page_params.cursor,
        )
        page_rows, next_cursor = page_backward(rows, limit)
        return Page(items=[_to_message_out(r) for r in page_rows], next_cursor=next_cursor)

    # ── API 6: GET /sessions/workflow/{workflow_id} ──

    async def get_or_create_workflow_session(
        self, user_id: str, account_id: str, workflow_id: str
    ) -> Session:
        existing = await self._repo.get_workflow_session(account_id, user_id, workflow_id)
        if existing is not None:
            return existing
        session_row = Session(
            id=new_id("session"),
            account_id=account_id,
            user_id=user_id,
            scope=SessionScope.workflow,
            workflow_id=workflow_id,
            title="Workflow Chat",
        )
        return await self._repo.create_session(session_row)

    # ── GET /sessions/app/{app_id}/session ──

    async def get_or_create_app_session(
        self, user_id: str, account_id: str, app_id: str
    ) -> Session:
        """The app's ONE chat, resumed. Same sticky rule a workflow already
        has: the app page's "Edit with Lavanya" has to land back in the
        conversation the user was having, not open a blank one beside it."""
        existing = await self._repo.get_app_session(account_id, user_id, app_id)
        if existing is not None:
            return existing
        return await self._repo.create_session(
            Session(
                id=new_id("session"),
                account_id=account_id,
                user_id=user_id,
                scope=SessionScope.app,
                app_id=app_id,
                title="App Chat",
            )
        )

    # ── Streaming chat turn (AG-UI) ──

    async def claim_turn(
        self,
        session_id: str,
        current_user: AuthClaims,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[ClaimedTurn, AgentContext | None]:
        """Claim the session for one turn. context is None when not granted."""
        claim = await self._repo.claim_chat_turn(
            session_id,
            current_user.account_id,
            current_user.user_id,
            Message(
                id=new_id("message"),
                session_id=session_id,
                role=MessageRole.user,
                parts_json=[{"type": "text", "text": text}],
                source_kind=MessageSourceKind.chat,
            ),
        )
        if claim.action == "not_found":
            raise SessionNotFoundError(f"Conversation session '{session_id}' not found")
        if not claim.granted:
            return claim, None
        stored = await self._load_document(claim, current_user)
        app_summary, pieces = await self._load_app_facts(claim, current_user)
        context = AgentContext(
            auth=current_user,
            conversation_id=session_id,
            workflow_id=claim.workflow_id,
            scope=claim.scope,
            app_id=claim.app_id,
            focus_ref=claim.focus_ref,
            app_summary=app_summary,
            pieces=pieces,
            user_message=text,
            # Timezone rides the same wire but is NOT suggestion data — it has its
            # own instruction, and leaving it here would tell the agent the user
            # "tapped a suggestion" on every single turn.
            metadata={k: v for k, v in (metadata or {}).items() if k != "timezone"},
            # Injected into the authoring agent's prompt rather than fetched by a
            # tool call — one read, and the agent can't forget to look.
            workflow_json=_document_of(stored),
            draft_version_id=str((stored or {}).get("draftVersionId") or ""),
            origin_template_id=claim.origin_template_id,
            kind=await self._turn_kind(claim, stored, text, session_id),
            user_timezone=_timezone_of(metadata),
            ports=ToolPorts(
                capability=_CapabilityAdapter(self._catalog_service, current_user.account_id),
                workflow=self._workflow_port,
                catalog=self._catalog_service,
                apps=(self._app_service() if callable(self._app_service) else None),
            ),
            message_history=_history_from_stored(claim.agent_history),
            plan=claim.state.plan,
        )
        return claim, context

    async def _load_document(
        self, claim: ClaimedTurn, current_user: AuthClaims,
    ) -> dict[str, Any] | None:
        """The document this turn authors against.

        Three sources, one shape — which is the whole point. An edit reads the
        user's draft; a session started from a template reads the template until
        the first save gives it a workflow of its own; a from-scratch session
        reads nothing and the agent composes.

        The template is only consulted when there is no workflow yet, so once the
        draft exists it takes over permanently and this stops being a special case.
        """
        if self._workflow_port is None:
            return None
        if claim.workflow_id:
            stored = await self._workflow_port.get_workflow(
                claim.workflow_id, current_user.account_id, caller=current_user,
            )
            return stored if isinstance(stored, dict) else None
        if claim.origin_template_id:
            stored = await self._workflow_port.get_template(
                claim.origin_template_id, current_user.account_id,
            )
            return stored if isinstance(stored, dict) else None
        return None

    async def _load_app_facts(
        self, claim: ClaimedTurn, current_user: AuthClaims,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """(app receipt, pieces index) for any turn that carries an app — read
        fresh from the DB every turn, never remembered from history. Receipts
        only: the index carries id/name/one line/status, never a document.

        Loaded on the app_id alone, not the scope: a workflow-scoped session
        that BELONGS to an app needs the pieces index too, so the save bridge
        can see whether its workflow is already a section (idempotent attach).
        """
        if not claim.app_id:
            return {}, []
        repo = self._app_repository() if callable(self._app_repository) else None
        if repo is None:
            return {}, []
        account_id = current_user.account_id
        app = await repo.get_app(claim.app_id, account_id)
        if app is None:
            return {}, []
        summary = {
            "id": app.id,
            "name": app.name,
            "description": app.description or "",
            "status": str(app.status),
            # What the app author agreed with the user (entity, stages,
            # intake) — small, structured, and the receipt renders it.
            "spec": dict(app.spec or {}),
        }
        pieces = []
        for section, workflow_id in await repo.list_sections(claim.app_id):
            pieces.append({
                "id": workflow_id,
                "name": section.name,
                # What the piece ACTUALLY does, read off its saved document —
                # never the user's request for it. Live, the author described
                # a one-step piece as logging to Sheets, flagging in Slack and
                # drafting in Gmail, none of which had been built.
                "description": await self._piece_summary(workflow_id, current_user),
                "status": str(section.design_status),
            })
        return summary, pieces

    async def _piece_summary(self, workflow_id: str | None, current_user: AuthClaims) -> str:
        """One line of what a piece does, from its document: its steps in
        order, or an assistant's brief."""
        if not workflow_id or self._workflow_port is None:
            return ""
        try:
            stored = await self._workflow_port.get_workflow(
                workflow_id, current_user.account_id, caller=current_user,
            )
        except Exception:  # noqa: BLE001 — a receipt, never a turn failure
            return ""
        document = _document_of(stored if isinstance(stored, dict) else None)
        steps = [
            str(node.get("name") or node.get("id") or "")
            for node in document.get("steps") or []
            if isinstance(node, dict)
        ]
        if steps:
            return "does: " + " → ".join(s for s in steps if s)
        brief = str(document.get("instructions") or "").strip()
        if brief:
            first = brief.split(". ")[0].strip()
            return "assistant: " + (first[:160] + ("…" if len(first) > 160 else ""))
        return ""

    async def _turn_kind(
        self,
        claim: ClaimedTurn,
        stored: dict[str, Any] | None,
        text: str,
        session_id: str,
    ) -> str:
        """What this turn authors — classified once, then read forever after.

        `_resolve_kind` is still the answer for every turn but one. The exception
        is the FIRST authoring turn of a from-scratch session: that is the only
        moment the question is open, because there is no workflow row to read the
        kind off and no earlier turn that already settled it. Three things have to
        be absent at once for that to be true:

          * no `workflow_id` — a bound session reads the row, which always wins
          * no `origin_template_id` — the template already fixed the kind
          * no `agent_history` — anything else means an earlier turn decided

        Deliberately NOT re-run per turn: the authoring agent, its operation
        grammar and the stored document are all chosen from this value, so a
        session that changed shape mid-conversation would be holding a document
        of the other kind.
        """
        if (
            self.kind_classifier is None
            or claim.workflow_id
            or claim.origin_template_id
            or claim.agent_history
            # The subject's call: app sessions have one author regardless of
            # kind, so the question the classifier answers never arises there.
            or not resolve_subject(claim.scope).classify_kind
        ):
            return _resolve_kind(claim, stored)
        return await kind_adapter.classify(self.kind_classifier, text, trace_id=session_id)

    async def complete_turn_from_context(
        self,
        session_id: str,
        context: AgentContext,
        state: ConversationState,
        *,
        error: str | None = None,
    ) -> str:
        """Persist the assistant turn. error records RUN_ERROR on the message.

        Also binds the workflow this turn authored: the session's `workflow_id` is
        the only thing later turns resolve their workflow from, and it rides the
        session update that happens here anyway.
        """
        if resolution := context.agent_outputs.get("plan_resolution"):
            # The user acted on a pending card this turn — answered or declined,
            # which is distinct from it being replaced by a newer card.
            await self._repo.resolve_pending_card(
                session_id,
                resolution["tool_call_id"],
                status=resolution["status"],
                operations=resolution.get("operations"),
            )
        if statuses := _plan_part_statuses(context):
            await self._repo.mark_plan_parts(session_id, statuses)
        saved = context.agent_outputs.get("saved_workflow") or {}
        # What a save binds is the subject's call: the workflow subject binds
        # the session to its workflow; the app subject binds nothing and moves
        # the focus to the new piece instead (the session stays the APP's).
        bound_workflow_id, bound_workflow_name = context.subject.bind_on_complete(
            context, saved,
        )
        msg = await self._repo.complete_chat_turn(
            session_id,
            Message(
                id=new_id("message"),
                session_id=session_id,
                role=MessageRole.assistant,
                parts_json=_build_parts(context, error),
                source_kind=MessageSourceKind.chat,
                status="error" if error else "complete",
                stop_reason=("agent_error" if error else None),
            ),
            agent_history_json=_history_to_stored(context.message_history),
            pending_action_json=state.to_dict(),
            workflow_id=bound_workflow_id,
            workflow_name=bound_workflow_name,
            # Focus persists so resume reopens where the user was. "" means the
            # app itself and is stored as NULL — the flag disambiguates "moved
            # back to the app" from "did not move".
            focus_ref=(context.focus_ref or None),
            focus_changed=context.focus_moved,
            # Written ONCE, by the turn that created the app (intake) — every
            # other turn passes None and touches nothing. The session stays a
            # pointer, never a copy: app facts are re-read fresh each turn.
            app_id=context.agent_outputs.get("created_app"),
            app_name=context.agent_outputs.get("created_app_name"),
            # Rides the UPDATE this call already issues, so it costs no extra
            # query. Unconditional on purpose: on the first turn it persists what
            # the classifier decided, and on every later turn it just re-writes
            # the value `_resolve_kind` derived, which keeps the session column
            # in step with the workflow row rather than drifting from it.
            kind=context.kind,
            # Lets a pending clarification this message answered resolve as
            # `answered` rather than blanket-`superseded`.
            user_message=context.user_message,
        )
        return str(msg.id)


def _timezone_of(metadata: dict[str, Any] | None) -> str:
    """The zone the browser reported with this turn, defaulting to UTC.

    Sent per turn rather than read from the profile: the profile records what the
    user once picked, this records where they actually are, and a schedule should
    follow the second. Either way it is a fact we hold, so it is never a question.
    """
    value = (metadata or {}).get("timezone")
    return value if isinstance(value, str) and value.strip() else "UTC"


def _resolve_kind(claim: ClaimedTurn, stored: dict[str, Any] | None) -> str:
    """What this turn is authoring — the single place the question is answered.

    Once the session is bound to a workflow, that workflow's `kind` wins and the
    session's own copy stops being consulted: the row IS the thing, and a session
    can be pointed at a workflow it did not create. The session copy only answers
    "what are we authoring?" in the window before a workflow exists, which is
    exactly when the classifier has to decide.

    Normalized through the registry, so the two rows and the orchestrator can
    never disagree about the vocabulary. Anything unset reads as `workflow`,
    matching the column default — an ordinary workflow is inspectable, an agent
    is not.
    """
    if claim.workflow_id and isinstance(stored, dict):
        return resolve_row_kind(stored.get("kind")).row_kind
    return resolve_row_kind(claim.kind).row_kind


def _document_of(stored: dict[str, Any] | None) -> dict[str, Any]:
    document = (stored or {}).get("workflowJson")
    return document if isinstance(document, dict) else {}


def _to_message_out(row: Message) -> MessageOut:
    return MessageOut(
        id=row.id,
        role=row.role,
        created_at=row.created_at.isoformat(),
        parts=[dict(p) for p in row.parts_json],
        source_kind=row.source_kind,
        status=row.status,
        stop_reason=row.stop_reason,
        optimistic_id=row.optimistic_id,
        gen_id=row.gen_id,
    )


def _build_parts(context: AgentContext, error: str | None = None) -> list[dict]:
    """Every interaction part serializes through `chat_engine.interactions`, the
    same module that shapes the live event — one body, two destinations."""
    if error:
        # A failed turn shows its error, never the empty-turn fallback below.
        return [{"type": "error", "error": error}]
    parts: list[dict] = []
    clarification = context.agent_outputs.get("clarification")
    if clarification and (items := clarification.get("items", [])):
        # No separate card id — the parent Message already has a stable id.
        parts.append(interactions.clarification(items).message_part())
    if plan := interactions.plan_approval_from_outputs(
        context.agent_outputs, workflow_id=context.workflow_id,
    ):
        parts.append(plan.message_part())
    if offer := context.agent_outputs.get("execution_offer"):
        parts.append(
            interactions.execution(
                offer["action"], offer["workflow_id"], offer.get("version_id"),
            ).message_part()
        )
    text = _extract_text(context)
    if text:
        parts.append({"type": "text", "text": text})
    # Nothing to show (e.g. the browser left mid-turn): say so, never a bare "Done.".
    return parts or [{"type": "text", "text": "I couldn't finish that. Please try again."}]


def _extract_text(context: AgentContext) -> str:
    result = context.agent_outputs.get("result")
    if isinstance(result, dict):
        return result.get("text", "")
    return ""


def _history_from_stored(raw: list[dict] | None) -> list[Any]:
    if not raw:
        return []
    return ModelMessagesTypeAdapter.validate_python(raw)


def _history_to_stored(messages: list[Any]) -> list[dict] | None:
    if not messages:
        return None
    dumped = ModelMessagesTypeAdapter.dump_python(messages, mode="json")
    return compact_history(dumped)


def _plan_part_statuses(context: AgentContext) -> dict[str, str]:
    """The plan card's checklist: built and skipped parts from the build's
    to-do, and "building" only for the part whose card or question is on screen
    now — a part cut off mid-build shows as not started, so it can be resumed."""
    outputs = context.agent_outputs
    statuses: dict[str, str] = {
        str(item["name"]): str(item["status"])
        for item in (context.plan or {}).get("items") or []
        if item.get("status") in ("built", "skipped")
    }
    building = str(outputs.get("building_part") or "")
    if building and building not in statuses and (
        outputs.get("pending_approval") or (outputs.get("clarification") or {}).get("items")
    ):
        statuses[building] = "building"
    return statuses
