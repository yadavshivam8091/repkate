"""Conversation Repository — DB operations.

One method per API. Grows as endpoints are added.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update

from repkate_backend.core.config import get_settings
from repkate_backend.core.logging import get_logger

from .models import Message, MessageRole, Session, SessionScope, SessionStatus
from .runtime.state import ClaimedTurn, ConversationState

log = get_logger(__name__)


def claim_is_stale(started_at: datetime | None, now: datetime, stale_after_sec: int) -> bool:
    """A RUNNING claim with no start time, or older than the window, lost its process."""
    return started_at is None or (now - started_at).total_seconds() >= stale_after_sec


def _answers_clarification(part: dict[str, Any], user_message: str) -> bool:
    """True when the user's message carries a `key: value` line for this card."""
    interaction = part.get("interaction") or {}
    if interaction.get("kind") != "clarification" or not user_message:
        return False
    keys = [str(item.get("key", "")) for item in interaction.get("items", [])]
    return any(key and f"{key}:" in user_message for key in keys)


def _parse_cursor(cursor: str) -> datetime:
    value = datetime.fromisoformat(cursor)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value




class ConversationRepository:

    def __init__(self, session_factory) -> None:
        self._session_factory = session_factory

    # ── API 2: GET /sessions ──

    async def list_sessions(self, user_id: str, account_id: str) -> list[Session]:
        async with self._session_factory() as db:
            result = await db.execute(
                select(Session)
                .where(Session.user_id == user_id, Session.account_id == account_id)
                .order_by(Session.updated_at.desc())
            )
            return list(result.scalars().all())

    # ── GET /sessions/app/{app_id}/workflow-sessions ──

    async def list_app_workflow_sessions(
        self, account_id: str, user_id: str, app_id: str
    ) -> list[Session]:
        """Active workflow-scoped sessions that BELONG to this app (their saved
        workflow attaches back to it). The client's dedupe set for "set this
        up" — newest first, so the first row is the one to resume."""
        async with self._session_factory() as db:
            result = await db.execute(
                select(Session)
                .where(
                    Session.account_id == account_id,
                    Session.user_id == user_id,
                    Session.app_id == app_id,
                    Session.scope == SessionScope.workflow,
                    Session.status == SessionStatus.active,
                )
                .order_by(Session.updated_at.desc())
            )
            return list(result.scalars().all())

    # ── API 3: POST /sessions ──

    async def create_session(self, session_row: Session) -> Session:
        async with self._session_factory() as db:
            db.add(session_row)
            await db.commit()
            await db.refresh(session_row)
            return session_row

    # ── API 4: GET /sessions/{id} ──

    async def get_session(self, session_id: str, account_id: str, user_id: str) -> Session | None:
        async with self._session_factory() as db:
            result = await db.execute(
                select(Session).where(
                    Session.id == session_id,
                    Session.account_id == account_id,
                    Session.user_id == user_id,
                )
            )
            return result.scalar_one_or_none()

    # ── API 5: GET /sessions/{id}/messages ──

    async def list_messages(
        self,
        session_id: str,
        account_id: str,
        user_id: str,
        *,
        limit: int,
        cursor: str | None = None,
    ) -> list[Message]:
        """The NEWEST ``limit`` messages, returned oldest-first for rendering.

        Chat pages BACKWARD: opening a session must show the end of the
        conversation, and scrolling up loads older messages (``cursor`` = the
        oldest one already held). Querying ascending instead would open a long
        session on its first-ever messages and hide everything recent.

        ``id`` is a tiebreaker so two messages sharing a timestamp (a fast
        turn) can't order nondeterministically between calls.
        """
        async with self._session_factory() as db:
            stmt = (
                select(Message)
                .where(Message.session_id == session_id)
                .order_by(Message.created_at.desc(), Message.id.desc())
            )
            if cursor:
                stmt = stmt.where(Message.created_at < _parse_cursor(cursor))
            stmt = stmt.limit(limit)
            result = await db.execute(stmt)
            rows = list(result.scalars().all())
            rows.reverse()
            return rows

    # ── API 6: GET /sessions/workflow/{workflow_id} ──

    async def get_workflow_session(
        self, account_id: str, user_id: str, workflow_id: str
    ) -> Session | None:
        async with self._session_factory() as db:
            result = await db.execute(
                select(Session).where(
                    Session.account_id == account_id,
                    Session.user_id == user_id,
                    Session.workflow_id == workflow_id,
                )
            )
            return result.scalar_one_or_none()

    # ── GET /sessions/app/{app_id}/session ──

    async def get_app_session(
        self, account_id: str, user_id: str, app_id: str
    ) -> Session | None:
        """This user's ONE app-scoped chat for this app — the app's own
        conversation, the counterpart of `get_workflow_session`."""
        async with self._session_factory() as db:
            result = await db.execute(
                select(Session).where(
                    Session.account_id == account_id,
                    Session.user_id == user_id,
                    Session.app_id == app_id,
                    Session.scope == SessionScope.app,
                )
            )
            return result.scalars().first()

    # ── Streaming chat turn (one transaction per side, not one per statement) ──

    async def claim_chat_turn(
        self, session_id: str, account_id: str, user_id: str, message_row: Message,
    ) -> ClaimedTurn:
        """Claim the session for one turn — the concurrency guard.

        All of it under a single `SELECT ... FOR UPDATE` on the session row, so two
        requests arriving together for the same session can't both start a turn:
        read the persisted `ConversationState`, ask it what to do with this message
        (`dispatch()`), and only if it may proceed mark the session RUNNING,
        supersede any pending interaction card, and save the user's message.

        Returns plain values read inside the transaction (never the ORM row — its
        attributes expire on commit). `action="not_found"` when the session is
        missing or isn't this user's, so the caller can 404 without a 2nd query.
        """
        async with self._session_factory() as db, db.begin():
            result = await db.execute(
                select(Session)
                .where(
                    Session.id == session_id,
                    Session.account_id == account_id,
                    Session.user_id == user_id,
                )
                .with_for_update()
            )
            session = result.scalar_one_or_none()
            if session is None:
                return ClaimedTurn(action="not_found")

            state = ConversationState.from_dict(session.pending_action_json or {})
            now = datetime.now(UTC)
            if state.is_running():
                # A live turn → 409. A claim older than the stale window (or with no
                # start time) belongs to a process that died before its release ran.
                started = session.active_gen_started_at
                stale_after = get_settings().conversation_turn_stale_after_sec
                if not claim_is_stale(started, now, stale_after):
                    return ClaimedTurn(action="busy")
                log.warning(
                    "chat_turn_taken_over", session_id=session_id, started_at=str(started),
                )

            state.set_running()
            session.active_gen_started_at = now
            session.pending_action_json = state.to_dict()
            # NOTE: the previous pending card is NOT superseded here — an
            # interjection ("what does this do?") must leave it answerable. It
            # is superseded when a turn produces a NEW card (complete_chat_turn)
            # or resolved when the user answers it (resolve_pending_card).
            db.add(message_row)
            return ClaimedTurn(
                action="granted",
                state=state,
                workflow_id=session.workflow_id or "",
                origin_template_id=session.origin_template_id or "",
                kind=session.kind,
                scope=str(session.scope),
                app_id=session.app_id or "",
                focus_ref=session.focus_ref or "",
                agent_history=session.agent_history_json,
            )

    async def _supersede_pending_card(self, db, session_id: str, user_message: str = "") -> None:
        """Resolve the most recent still-pending card: a clarification the user's
        message actually answered is `answered`; anything else is superseded."""
        result = await db.execute(
            select(Message)
            .where(
                Message.session_id == session_id,
                Message.role == MessageRole.assistant,
            )
            .order_by(Message.created_at.desc())
        )
        for msg in result.scalars().all():
            for part in msg.parts_json:
                if (
                    isinstance(part, dict)
                    and part.get("type") == "interaction"
                    and part.get("status") == "pending"
                ):
                    if _answers_clarification(part, user_message):
                        part["status"] = "answered"
                        part["response_text"] = user_message.strip()
                    else:
                        part["status"] = "superseded"
                        part["response_text"] = "Superseded by a newer request"
                    await db.execute(
                        update(Message)
                        .where(Message.id == msg.id)
                        .values(parts_json=msg.parts_json)
                    )
                    return


    async def complete_chat_turn(
        self,
        session_id: str,
        message_row: Message,
        *,
        agent_history_json: list[dict] | None,
        pending_action_json: dict | None,
        workflow_id: str | None = None,
        workflow_name: str | None = None,
        kind: str = "",
        focus_ref: str | None = None,
        focus_changed: bool = False,
        app_id: str | None = None,
        app_name: str | None = None,
        user_message: str = "",
    ) -> Message:
        """Save the assistant's message + update session state — one commit.

        `workflow_id` binds the session to the workflow this turn authored. Every
        later turn resolves its workflow from that column alone, so without it the
        session stays empty and each edit authors against nothing.
        """
        values: dict[str, Any] = {
            "agent_history_json": agent_history_json,
            "pending_action_json": pending_action_json,
        }
        if kind:
            # What this session is authoring. Written every turn because the value
            # is derived, not accumulated — see `_turn_kind`.
            values["kind"] = kind
        if workflow_id:
            # Supersedes a stale binding on purpose: this turn's workflow IS the
            # session's subject, and a compose that failed and was retried leaves
            # a dead id behind that must not win.
            values["workflow_id"] = workflow_id
            if workflow_name:
                values["title"] = workflow_name
        if focus_changed:
            # A flag rather than truthiness: None is a real value here (focus
            # back on the app itself), not "leave it alone".
            values["focus_ref"] = focus_ref
        if app_id:
            # An app session that CREATED its app mid-turn (intake) binds here.
            # Truthiness is safe: a session never legitimately unbinds its app.
            values["app_id"] = app_id
            if app_name:
                # Same reason the workflow branch titles the session: the list
                # of conversations is unreadable when every app reads
                # "New Workflow".
                values["title"] = app_name
        async with self._session_factory() as db:
            if any(
                isinstance(part, dict) and part.get("type") == "interaction"
                for part in message_row.parts_json
            ):
                # One pending card at a time: a turn that asks something new
                # replaces whatever was still waiting.
                await self._supersede_pending_card(db, session_id, user_message)
            db.add(message_row)
            await db.execute(update(Session).where(Session.id == session_id).values(**values))
            await db.commit()
            await db.refresh(message_row)
            return message_row

    async def mark_plan_parts(self, session_id: str, statuses: dict[str, str]) -> None:
        """Write each part's build state onto the newest APP plan card — the
        card the person pressed Build on turns into the build's checklist,
        ticking as parts attach. `statuses` is part name → building|built|skipped."""
        if not statuses:
            return
        wanted = {name.strip().lower(): status for name, status in statuses.items()}
        async with self._session_factory() as db:
            result = await db.execute(
                select(Message)
                .where(Message.session_id == session_id, Message.role == MessageRole.assistant)
                .order_by(Message.created_at.desc())
            )
            for msg in result.scalars().all():
                for part in msg.parts_json:
                    if not (isinstance(part, dict) and part.get("type") == "interaction"):
                        continue
                    interaction = part.get("interaction") or {}
                    if (interaction.get("target") or {}).get("kind") != "app":
                        continue
                    changed = False
                    for change in interaction.get("changes") or []:
                        status = wanted.get(str(change.get("name") or "").strip().lower())
                        if status and change.get("status") != status:
                            change["status"] = status
                            changed = True
                    if changed:
                        await db.execute(
                            update(Message)
                            .where(Message.id == msg.id)
                            .values(parts_json=msg.parts_json)
                        )
                        await db.commit()
                    return

    async def resolve_pending_card(
        self,
        session_id: str,
        tool_call_id: str,
        *,
        status: str,
        note: str = "",
        operations: list | None = None,
    ) -> None:
        """Mark the pending card carrying `tool_call_id` answered/declined — the
        user acted on it, which is different from it being replaced.

        `operations` are the ANSWERED batch (card values folded in); stored over
        the original proposal so the resolved card shows what the user actually
        approved, not the pre-answer blanks."""
        async with self._session_factory() as db:
            result = await db.execute(
                select(Message)
                .where(Message.session_id == session_id, Message.role == MessageRole.assistant)
                .order_by(Message.created_at.desc())
            )
            for msg in result.scalars().all():
                for part in msg.parts_json:
                    if (
                        isinstance(part, dict)
                        and part.get("type") == "interaction"
                        and part.get("status") == "pending"
                        and (part.get("interaction") or {}).get("tool_call_id") == tool_call_id
                    ):
                        part["status"] = status
                        if note:
                            part["response_text"] = note
                        if operations is not None:
                            part["interaction"]["operations"] = operations
                            # Answered ops carry the values — a stale `missing` would
                            # render the same field a second time, empty.
                            part["interaction"]["missing"] = []
                        await db.execute(
                            update(Message)
                            .where(Message.id == msg.id)
                            .values(parts_json=msg.parts_json)
                        )
                        await db.commit()
                        return
