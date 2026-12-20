"""Conversation ORM models."""

from __future__ import annotations

import enum
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class SessionScope(enum.StrEnum):
    control_plane = "control_plane"
    workflow = "workflow"
    assistant = "assistant"
    #: ONE session that authors an app plus the workflows inside it (its
    #: "pieces"). The pieces get no sessions of their own — they are authored
    #: headlessly through the operations pipeline, and `focus_ref` says which
    #: one the conversation is looking at.
    app = "app"


class SessionStatus(enum.StrEnum):
    active = "active"
    draft = "draft"
    archived = "archived"


class MessageRole(enum.StrEnum):
    user = "user"
    assistant = "assistant"
    system = "system"


class MessageSourceKind(enum.StrEnum):
    chat = "chat"
    tool_result = "tool_result"
    runtime = "runtime"
    system = "system"


def _enum_values(enum_cls: type[enum.StrEnum]) -> list[str]:
    return [member.value for member in enum_cls]


class Session(Base, IdMixin, TimestampMixin):
    """One user-owned control-plane or workflow conversation session."""

    __tablename__ = "conversation_session"
    __table_args__ = (
        Index(
            "ix_conversation_session_account_user_last_message",
            "account_id",
            "user_id",
            "last_message_at",
        ),
        # Per-user-per-(account[,workflow]) session keys: the session is scoped to
        # (account_id, user_id[, workflow_id]) for privacy (one user's chat is never
        # visible to another, and a user in two accounts gets distinct sessions).
        Index(
            "uq_conversation_session_user_control_plane",
            "account_id",
            "user_id",
            unique=True,
            postgresql_where=text("scope = 'control_plane'"),
        ),
        Index(
            "uq_conversation_session_user_workflow",
            "account_id",
            "user_id",
            "workflow_id",
            unique=True,
            postgresql_where=text("workflow_id IS NOT NULL"),
        ),
        # An app has ONE chat, the same way a workflow does: reopening the app
        # returns to the conversation you were having, never a blank thread.
        # `scope = 'app'` in the predicate because a workflow-scoped session
        # also carries `app_id` (the piece it builds for that app).
        Index(
            "uq_conversation_session_user_app",
            "account_id",
            "user_id",
            "app_id",
            unique=True,
            postgresql_where=text("app_id IS NOT NULL AND scope = 'app'"),
        ),
    )

    account_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scope: Mapped[SessionScope] = mapped_column(
        SAEnum(
            SessionScope,
            name="conversation_session_scope_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        index=True,
    )
    status: Mapped[SessionStatus] = mapped_column(
        SAEnum(
            SessionStatus,
            name="conversation_session_status_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=SessionStatus.active,
        server_default=SessionStatus.active.value,
        index=True,
    )
    #: workflow | agent_workflow — what this conversation is authoring. Only
    #: consulted while ``workflow_id`` is null: the classifier has to pick a kind
    #: before there is a row to read it off, and once there is one that row wins.
    kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default="workflow", server_default="workflow"
    )
    workflow_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("workflow.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    #: The app an `app`-scoped session authors — its `workflow_id` counterpart —
    #: or the app a `workflow`-scoped session BELONGS to: the workflow it saves
    #: is attached back to that app (the cross-rail bridge).
    #: Set at creation and never rebound.
    app_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("product_app.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    #: What an `app` session is looking at: NULL means the app itself, a
    #: workflow id means that piece. Persisted so resume reopens where the
    #: user was, never re-derived from chat history.
    focus_ref: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        nullable=True,
    )
    #: Template the session was seeded from. Soft reference (no FK) — the template
    #: table is not part of the V1 baseline.
    origin_template_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        nullable=True,
        index=True,
    )
    #: Authoring draft this session is composing (distinct from origin_template_id,
    #: which records the template the session was seeded from).
    draft_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    pending_action_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    #: Agent-memory log: the chat engine's own cumulative message history
    #: (Pydantic AI ``all_messages_json``) so the LLM remembers prior tool calls
    #: across turns. Engine-specific *derived* state — the Message table is canonical.
    agent_history_json: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)
    last_message_at: Mapped[Any | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Monotonic per-session frame counter (gateway-assigned under a row lock). The
    #: durable stream's ordering/resume key: every persisted frame's ``seq`` is the
    #: next value of this counter, and the SSE event ``id`` equals that ``seq``.
    next_seq: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    #: Monotonic per-session assistant generation counter. Minted under the same
    #: row lock as frame ``seq`` so barge-in terminal frames and replacement START
    #: frames have deterministic ordering.
    next_gen: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    active_gen_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active_gen_message_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        nullable=True,
    )
    active_gen_started_at: Mapped[Any | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    active_run_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    queued_turns: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )


class Message(Base, IdMixin, TimestampMixin):
    """Stored user or assistant message for one session."""

    __tablename__ = "conversation_message"
    __table_args__ = (
        Index(
            "ix_conversation_message_session_created",
            "session_id",
            "created_at",
        ),
        # Seq-ordered frame replay for SSE Last-Event-ID resume (frames carry a seq).
        Index(
            "ix_conversation_message_session_seq",
            "session_id",
            "seq",
        ),
        Index(
            "uq_conversation_message_session_optimistic_id",
            "session_id",
            "optimistic_id",
            unique=True,
            postgresql_where=text("optimistic_id IS NOT NULL"),
        ),
        Index(
            "uq_conversation_message_session_assistant_gen",
            "session_id",
            "gen_id",
            unique=True,
            postgresql_where=text("gen_id IS NOT NULL AND role = 'assistant'"),
        ),
    )

    session_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH),
        ForeignKey("conversation_session.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[MessageRole] = mapped_column(
        SAEnum(
            MessageRole,
            name="conversation_message_role_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    parts_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    parts_schema_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    source_kind: Mapped[MessageSourceKind] = mapped_column(
        SAEnum(
            MessageSourceKind,
            name="conversation_message_source_kind_enum",
            native_enum=False,
            validate_strings=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=MessageSourceKind.chat,
        server_default=MessageSourceKind.chat.value,
    )
    #: Session-scoped frame sequence (NULL for non-streamed messages). Set when the
    #: message is a durable push frame; the SSE event ``id`` equals this value.
    seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: Soft references (no FK) — the workflow_run and user_interaction tables are not
    #: part of the V1 baseline.
    related_run_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        nullable=True,
        index=True,
    )
    related_interaction_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH),
        nullable=True,
        index=True,
    )
    gen_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    optimistic_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
    status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="complete",
        server_default="complete",
    )
    stop_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
