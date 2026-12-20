"""Capability tools — two-level catalog discovery plus one detail lookup. The catalog is a tree the refs already encode ({category}.{provider}.{action}:"""


from __future__ import annotations

import json
from typing import Any

from pydantic_ai import RunContext

#: Judgement — summarise, classify, draft, decide — is a PLATFORM `agent.*`
#: capability, and the prompts say so; live, the workflow author still built
#: "AI triage" on `connector.mistral_ai.create_chat_completion`, and on
#: `connector.textcortex_ai.send_prompt` once Mistral was blocked. So vendors
#: are recognised by the catalog's own "AI / ML" grouping (see
#: `CapabilityCatalogService.model_vendor_providers`), hidden from the authors'
#: discovery and refused at apply — the same treatment raw-HTTP escape hatches
#: get in `_CapabilityAdapter`. Power users still see them in the canvas picker.


def provider_of(capability_ref: str) -> str:
    """`connector.slack.send_message` → `slack`; anything else → ""."""
    parts = str(capability_ref or "").split(".")
    return parts[1] if len(parts) >= 3 and parts[0] == "connector" else ""


def register(registrar: Any) -> None:
    @registrar.tool(name="search_providers")
    async def search_providers(ctx: RunContext[Any], query: str) -> str:
        """Find which apps/providers can do something.

        Searches all providers by name and description; returns the ranked
        matches with their category and action count. An empty result means the
        platform genuinely has no provider for it — say so instead of guessing.
        """
        results = await ctx.deps.ports.capability.search_providers(query)
        return json.dumps(results)

    @registrar.tool(name="list_actions")
    async def list_actions(ctx: RunContext[Any], provider: str) -> str:
        """Every action and trigger one provider offers (triggers listed first).

        Compact rows: capability_ref, type, name, description, required inputs.
        Call `capability_details` on the refs you actually pick to get their
        full schemas before wiring.
        """
        results = await ctx.deps.ports.capability.list_actions(provider)
        return json.dumps(results)

    @registrar.tool(name="capability_details")
    async def capability_details(ctx: RunContext[Any], capability_ref: str) -> str:
        """One capability's full input and output schemas.

        Use this before wiring references: every `{{$.steps.<id>.output...}}`
        you write must resolve inside the producing capability's output_schema.
        `{"available": false}` means the ref doesn't exist — never invent one.
        """
        result = await ctx.deps.ports.capability.capability_details(capability_ref)
        return json.dumps(result)
