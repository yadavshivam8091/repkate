"""Live-probe driver for the app authoring agent.

Drives the REAL chat runtime (real AppAuthoringAgent, real prompt, real tool
wiring, real authoring_llm adapter) against the LIVE dev DB, the way the tests
drive it but with the production model. Nothing is mocked.

We consume `_turn_events` directly (the native event stream run_chat_turn wraps
for AG-UI) so we can read `context.agent_outputs` and DB state after each turn
without decoding SSE. Same turn logic, same DB writes as production.

Usage:
    uv run python -m probes.app_author.driver <scenario_module>
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic_ai import AgentRunResultEvent

from repkate_backend.common.ids import new_id
from repkate_backend.core.container import get_session_factory
from repkate_backend.main import create_app
from repkate_backend.modules.conversation_service_v1.chat_engine.agui_stream import (
    Emit,
    Say,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.chat_runtime import (
    _turn_events,
)
from repkate_backend.modules.conversation_service_v1.chat_engine.interactions import (
    plan_approval_from_outputs,
)
from repkate_backend.modules.conversation_service_v1.schemas import SessionCreate
from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.user_service.models import (  # noqa: F401
    Account,
    AccountType,
    MemberRole,
    Membership,
    User,
)

PRICING = {"gpt-5.6-luna": (0.20, 1.20)}


class Turn:
    def __init__(self, user: str) -> None:
        self.user = user
        self.reply: str = ""
        self.say: list[str] = []
        self.card: dict[str, Any] | None = None
        self.clarification: dict[str, Any] | None = None
        self.open_panel: dict[str, Any] | None = None
        self.execution_offer: dict[str, Any] | None = None
        self.agent_outputs: dict[str, Any] = {}
        self.app_summary: dict[str, Any] = {}
        self.intent_type: str = ""
        self.tokens_in = 0
        self.tokens_out = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "user": self.user,
            "reply": self.reply,
            "say": self.say,
            "intent_type": self.intent_type,
            "app_summary": self.app_summary,
            "card": self.card,
            "clarification": self.clarification,
            "open_panel": self.open_panel,
            "execution_offer": self.execution_offer,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
        }


class Probe:
    def __init__(self, app: Any, sf: Any, account_id: str, user_id: str) -> None:
        self.app = app
        self.sf = sf
        self.auth = AuthClaims(
            user_id=user_id, account_id=account_id, role_key="owner",
        )
        self.service = app.state._conversation_v1_service
        self.intent_agent = app.state._intent_agent
        self.orchestrator = app.state._orchestrator
        self.session_id: str = ""
        self.turns: list[Turn] = []

    async def new_app_session(self, title: str = "probe-app-session") -> str:
        return await self.new_session("app", title=title)

    async def new_session(
        self, scope: str, *, title: str = "probe-session", app_id: str | None = None,
    ) -> str:
        """Any rail: `app` (the app's own chat), `workflow` (a from-scratch or
        template build), or `workflow` + `app_id` (the app page's "Set this up"
        hop, whose save bridges back into the app)."""
        row = await self.service.create_session(
            self.auth.user_id, self.auth.account_id,
            SessionCreate(scope=scope, title=title, app_id=app_id),
        )
        self.session_id = row.id
        return row.id

    async def send(self, text: str, metadata: dict[str, Any] | None = None) -> Turn:
        turn = Turn(text)
        claim, context = await self.service.claim_turn(
            self.session_id, self.auth, text, metadata=metadata or {},
        )
        if context is None or claim.state is None:
            turn.reply = f"[NOT CLAIMED: {claim.action}]"
            self.turns.append(turn)
            return turn
        state = claim.state
        error: str | None = None
        try:
            async for ev in _turn_events(
                None, context, state, self.intent_agent, self.orchestrator,
            ):
                if isinstance(ev, Say):
                    turn.say.append(ev.text)
                elif isinstance(ev, Emit):
                    _capture_emit(turn, ev)
                elif isinstance(ev, AgentRunResultEvent):
                    usage = getattr(ev.result, "usage", None)
                    u = usage() if callable(usage) else usage
                    if u is not None:
                        turn.tokens_in += getattr(u, "input_tokens", 0) or getattr(u, "request_tokens", 0) or 0
                        turn.tokens_out += getattr(u, "output_tokens", 0) or getattr(u, "response_tokens", 0) or 0
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
            turn.reply = f"[TURN ERROR: {error}]"
        # Same release handle_chat performs: a leg that raised leaves the
        # state RUNNING, and persisting that would reject every later turn.
        if state.is_running():
            state.set_idle()
        turn.intent_type = context.intent_type
        turn.agent_outputs = dict(context.agent_outputs)
        turn.app_summary = dict(context.app_summary)
        result = (context.agent_outputs.get("result") or {}).get("text")
        if error:
            pass  # keep the error visible — never paper it over with a partial reply
        elif result:
            turn.reply = str(result)
        elif turn.say:
            turn.reply = "\n".join(turn.say)
        if turn.clarification is None and (asked := context.agent_outputs.get("clarification")):
            turn.clarification = {
                "kind": "clarification",
                "items": [i.model_dump() if hasattr(i, "model_dump") else i
                          for i in asked.get("items") or []],
            }
        # Card (plan) straight off outputs.
        plan = plan_approval_from_outputs(
            context.agent_outputs, workflow_id=context.workflow_id,
        )
        if plan is not None:
            turn.card = plan.event_value()
        await self.service.complete_turn_from_context(
            self.session_id, context, state, error=error,
        )
        self.turns.append(turn)
        return turn

    def transcript(self, scenario: str) -> dict[str, Any]:
        tin = sum(t.tokens_in for t in self.turns)
        tout = sum(t.tokens_out for t in self.turns)
        pin, pout = PRICING.get("gpt-5.6-luna", (0, 0))
        cost = tin / 1_000_000 * pin + tout / 1_000_000 * pout
        return {
            "scenario": scenario,
            "session_id": self.session_id,
            "model": "gpt-5.6-luna",
            "tokens_in": tin,
            "tokens_out": tout,
            "cost_usd": round(cost, 5),
            "turns": [t.to_dict() for t in self.turns],
        }


def _capture_emit(turn: Turn, emit: Emit) -> None:
    ev = emit.event
    name = getattr(ev, "name", None)
    val = getattr(ev, "value", None)
    if name is None:
        return
    n = str(name)
    if n.endswith("interaction") or n == "interaction":
        kind = (val or {}).get("kind") if isinstance(val, dict) else None
        if kind == "clarification":
            turn.clarification = val
        elif kind in ("plan_approval", "execution"):
            if kind == "execution":
                turn.execution_offer = val
            else:
                turn.card = val
    elif "open_panel" in n:
        turn.open_panel = val


async def seed_probe_account(sf: Any) -> tuple[str, str]:
    """Create a probe account+user directly via raw SQL (sidesteps the PII
    email ORM machinery). Tagged obviously for cleanup."""
    import asyncpg
    tag = uuid.uuid4().hex[:8]
    account_id = new_id("account")
    user_id = new_id("user")
    email = f"probe-appauthor-{tag}@probe.invalid"
    ehash = f"probe{tag}"  # not a real hash; unique enough for the constraint
    conn = await asyncpg.connect(
        "postgresql://repkate:repkate_dev@localhost:5432/repkate"
    )
    try:
        await conn.execute(
            "insert into account (id, account_type, email, email_hash, country, "
            "is_email_verified, status) values ($1,'organization',$2,$3,'IN',true,'active')",
            account_id, email, ehash,
        )
        await conn.execute(
            'insert into "user" (id, email, email_hash, is_active) '
            "values ($1,$2,$3,true)",
            user_id, email, ehash,
        )
    finally:
        await conn.close()
    return account_id, user_id


async def cleanup_account(sf: Any, account_id: str, user_id: str = "") -> dict[str, int]:
    """Delete every probe row for this account. Returns counts."""
    import asyncpg
    counts: dict[str, int] = {}
    conn = await asyncpg.connect(
        "postgresql://repkate:repkate_dev@localhost:5432/repkate"
    )
    try:
        # child rows first (FK order); best-effort per table
        for table, col in [
            ("product_app_source", None),
            ("product_app_transformer", None),
            ("product_app_run", None),
            ("product_app_section", None),
            ("product_app_version", None),
            ("product_app", "account_id"),
            ("conversation_message", None),
            ("conversation_session", "account_id"),
            ("workflow_version", None),
            ("workflow", "account_id"),
            ("activity_event", "account_id"),
            ("membership", "account_id"),
            ("user", "account_id"),
            ("account", "id"),
        ]:
            try:
                if table in ("product_app_source", "product_app_transformer"):
                    r = await conn.execute(
                        f"delete from {table} where section_id in "
                        "(select s.id from product_app_section s join product_app a "
                        "on s.app_id=a.id where a.account_id=$1)", account_id)
                elif table == "product_app_run":
                    r = await conn.execute(
                        "delete from product_app_run where account_id=$1", account_id)
                elif table == "product_app_section":
                    r = await conn.execute(
                        "delete from product_app_section where app_id in "
                        "(select id from product_app where account_id=$1)", account_id)
                elif table == "product_app_version":
                    r = await conn.execute(
                        "delete from product_app_version where app_id in "
                        "(select id from product_app where account_id=$1)", account_id)
                elif table == "conversation_message":
                    r = await conn.execute(
                        "delete from conversation_message where session_id in "
                        "(select id from conversation_session where account_id=$1)", account_id)
                elif table == "workflow_version":
                    r = await conn.execute(
                        "delete from workflow_version where workflow_id in "
                        "(select id from workflow where account_id=$1)", account_id)
                elif table == "user":
                    r = await conn.execute('delete from "user" where id=$1', user_id)
                elif table == "membership":
                    r = await conn.execute(
                        "delete from membership where account_id=$1", account_id)
                else:
                    r = await conn.execute(
                        f"delete from {table} where {col}=$1", account_id)
                counts[table] = int(r.split()[-1]) if r else 0
            except Exception as exc:  # noqa: BLE001
                counts[table] = -1
                print(f"  cleanup {table} failed: {exc}")
    finally:
        await conn.close()
    return counts
