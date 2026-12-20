"""AG-UI wire frames — the single streaming vocabulary. This replaces the bespoke ``part`` strings: the orchestrator (producer) builds"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict


class AGUIEvent(enum.StrEnum):
    """AG-UI event taxonomy (the ``type`` of every frame)."""

    run_started = "RUN_STARTED"
    run_finished = "RUN_FINISHED"
    run_error = "RUN_ERROR"
    run_cancelled = "RUN_CANCELLED"
    step_started = "STEP_STARTED"
    step_finished = "STEP_FINISHED"
    step_error = "STEP_ERROR"
    tool_call_start = "TOOL_CALL_START"
    tool_call_args = "TOOL_CALL_ARGS"
    tool_call_end = "TOOL_CALL_END"
    tool_call_result = "TOOL_CALL_RESULT"
    text_message_start = "TEXT_MESSAGE_START"
    text_message_content = "TEXT_MESSAGE_CONTENT"
    text_message_end = "TEXT_MESSAGE_END"
    # reasoning_message_start = "REASONING_MESSAGE_START"          # Not currently active
    # reasoning_message_content = "REASONING_MESSAGE_CONTENT"      # Not currently active
    # reasoning_message_end = "REASONING_MESSAGE_END"              # Not currently active
    state_snapshot = "STATE_SNAPSHOT"
    state_delta = "STATE_DELTA"
    messages_snapshot = "MESSAGES_SNAPSHOT"
    custom = "CUSTOM"


#: Terminal run frames — every run must end with exactly one of these.
TERMINAL_RUN_EVENTS: frozenset[str] = frozenset(
    {
        AGUIEvent.run_finished.value,
        AGUIEvent.run_error.value,
        AGUIEvent.run_cancelled.value,
    }
)

RUN_CANCELLED_REASONS: frozenset[str] = frozenset(
    {
        "superseded_by_user",
        "edit_superseded",
        "user_stop",
        "hitl_ttl_expired",
    }
)

TEXT_MESSAGE_FINISH_REASONS: frozenset[str] = frozenset({"stop", "tool_call", "interrupt"})
TEXT_MESSAGE_INTERRUPT_CAUSES: frozenset[str] = frozenset(
    {"user_barge_in", "agent_hitl", "natural_stop", "worker_lost"}
)


class PanelComponent(enum.StrEnum):
    """Built-in panel registry keys. The backend sends a STABLE SEMANTIC KEY (never
    JSX); the FE maps key → component. Extensible: a new panel = a new key here."""

    workflow_graph = "workflow_graph"
    run_live = "run_live"
    diff_view = "diff_view"


class PanelMode(enum.StrEnum):
    build = "build"
    run = "run"


#: Version of the panel key catalog + prop-schema contract (bump on breaking prop
#: changes). The FE advertises its supported version; the gateway degrades if older.
PANEL_CONTRACT_VERSION = 1


class PanelContractError(ValueError):
    """The backend tried to emit a panel that violates the registry contract.

    Raised at emit time (``builders.open_panel``) for an unknown component key, a
    mode the panel doesn't support, a missing required prop, or a live-view rule
    mismatch. The backend is the trusted producer, so a bad panel is a bug we want
    to fail fast on — distinct from the FE-side *unknown-key fallback* (forward
    compat for a panel a given FE build doesn't recognize, handled via ``fallback``).
    """


@dataclass(frozen=True)
class PanelSpec:
    """The contract for one panel key: which modes it's valid in, what props it
    requires, and whether it carries a runtime live view. ``title`` is the human
    label the FE renders as a fallback when it can't render the rich component
    (unknown key, or ``component_version`` newer than the FE supports)."""

    title: str
    modes: frozenset[PanelMode]
    required_props: tuple[str, ...] = ()
    requires_live_view: bool = False


#: The single source of truth for panel keys + per-key prop schemas. A new panel =
#: a new entry here (extensibility), NOT an arbitrary component string. Shared by the
#: backend (validate-on-emit) and the FE (key catalog + fallback rendering).
PANEL_REGISTRY: dict[PanelComponent, PanelSpec] = {
    PanelComponent.workflow_graph: PanelSpec(
        title="Workflow",
        modes=frozenset({PanelMode.build, PanelMode.run}),
    ),
    PanelComponent.run_live: PanelSpec(
        title="Live run",
        modes=frozenset({PanelMode.run}),
        requires_live_view=True,
    ),
    PanelComponent.diff_view: PanelSpec(
        title="Changes",
        modes=frozenset({PanelMode.build}),
        required_props=("base_version_id", "target_version_id"),
    ),
}


def validate_panel(
    *,
    component: str,
    mode: str,
    props: dict[str, Any] | None,
    live_view: dict[str, Any] | None,
) -> PanelSpec:
    """Check a panel against the registry and return its spec (for the fallback).

    Raises :class:`PanelContractError` for an unknown component key, an unsupported
    mode, a missing required prop, or a live-view rule mismatch.
    """
    try:
        key = PanelComponent(component)
    except ValueError as exc:
        raise PanelContractError(
            f"unknown panel component {component!r}; "
            f"known: {sorted(c.value for c in PanelComponent)}"
        ) from exc
    spec = PANEL_REGISTRY[key]
    try:
        panel_mode = PanelMode(mode)
    except ValueError as exc:
        raise PanelContractError(f"unknown panel mode {mode!r}") from exc
    if panel_mode not in spec.modes:
        raise PanelContractError(
            f"panel {component!r} does not support mode {mode!r}; "
            f"valid: {sorted(m.value for m in spec.modes)}"
        )
    missing = [p for p in spec.required_props if p not in (props or {})]
    if missing:
        raise PanelContractError(f"panel {component!r} missing required props: {missing}")
    if spec.requires_live_view and live_view is None:
        raise PanelContractError(f"panel {component!r} requires a live_view")
    if live_view is not None and not spec.requires_live_view:
        raise PanelContractError(f"panel {component!r} does not accept a live_view")
    return spec


class AGUIFrame(BaseModel):
    """Permissive AG-UI wire frame for the push ingress.

    Only ``type`` is required; all other fields ride as extras so the durable
    frame log and the FE stay forward-compatible (unknown event types / fields are
    carried, not rejected — clients ignore what they don't understand).

    **Arbitrary-depth nesting (span model):** every frame may carry ``node_id``
    (this step/substep/operation's id) + ``parent_id`` (the enclosing node's
    ``node_id``; ``None`` = top-level, i.e. a direct child of the run). The FE
    rebuilds a tree of ANY depth from these edges — exactly like trace spans
    (``runId`` is the trace, ``node_id``≈span, ``parent_id``≈parent span).
    """

    model_config = ConfigDict(extra="allow")

    type: str
    node_id: str | None = None
    parent_id: str | None = None
    gen_id: int | None = None


def _frame(
    event: AGUIEvent,
    *,
    ref_id: str | None = None,
    workflow_id: str | None = None,
    run_id: str | None = None,
    node_id: str | None = None,
    parent_id: str | None = None,
    gen_id: int | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """Assemble a frame dict: AG-UI ``type`` + envelope + nesting + non-null fields."""
    frame: dict[str, Any] = {"type": event.value}
    if run_id is not None:
        frame["runId"] = run_id
    if ref_id is not None:
        frame["ref_id"] = ref_id
    if workflow_id is not None:
        frame["workflow_id"] = workflow_id
    if node_id is not None:
        frame["node_id"] = node_id
    if parent_id is not None:
        frame["parent_id"] = parent_id
    if gen_id is not None:
        frame["gen_id"] = gen_id
    frame.update({key: value for key, value in fields.items() if value is not None})
    return frame


class builders:  # noqa: N801 - a namespace of frame builders, used as ``builders.run_started``
    """Typed builders — the producer's only way to make frames (constrains ``type``)."""

    @staticmethod
    def run_started(
        *,
        run_id: str,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        operation: str | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.run_started,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            operation=operation,
        )

    @staticmethod
    def run_finished(
        *,
        run_id: str,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        operation: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.run_finished,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            operation=operation,
            result=result,
        )

    @staticmethod
    def run_error(
        *,
        run_id: str,
        message: str,
        code: str | None = None,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        operation: str | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.run_error,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            operation=operation,
            message=message,
            code=code,
        )

    @staticmethod
    def run_cancelled(
        *,
        run_id: str,
        reason: str,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        gen_id: int | None = None,
        operation: str | None = None,
    ) -> dict[str, Any]:
        if reason not in RUN_CANCELLED_REASONS:
            raise ValueError(
                f"invalid RUN_CANCELLED reason {reason!r}; "
                f"expected one of {sorted(RUN_CANCELLED_REASONS)}"
            )
        return _frame(
            AGUIEvent.run_cancelled,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            gen_id=gen_id,
            operation=operation,
            reason=reason,
        )

    @staticmethod
    def text_message_start(
        *,
        message_id: str,
        gen_id: int,
        run_id: str | None = None,
        ref_id: str | None = None,
        role: str = "assistant",
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.text_message_start,
            run_id=run_id,
            ref_id=ref_id,
            gen_id=gen_id,
            messageId=message_id,
            role=role,
        )

    @staticmethod
    def text_message_content(
        *,
        message_id: str,
        gen_id: int,
        delta: str,
        run_id: str | None = None,
        ref_id: str | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.text_message_content,
            run_id=run_id,
            ref_id=ref_id,
            gen_id=gen_id,
            messageId=message_id,
            delta=delta,
        )

    @staticmethod
    def text_message_end(
        *,
        message_id: str,
        gen_id: int,
        finish_reason: str,
        interrupt_cause: str | None = None,
        run_id: str | None = None,
        ref_id: str | None = None,
    ) -> dict[str, Any]:
        if finish_reason not in TEXT_MESSAGE_FINISH_REASONS:
            raise ValueError(
                f"invalid TEXT_MESSAGE_END finishReason {finish_reason!r}; "
                f"expected one of {sorted(TEXT_MESSAGE_FINISH_REASONS)}"
            )
        if finish_reason == "interrupt":
            if interrupt_cause not in TEXT_MESSAGE_INTERRUPT_CAUSES:
                raise ValueError(
                    f"invalid TEXT_MESSAGE_END interrupt_cause {interrupt_cause!r}; "
                    f"expected one of {sorted(TEXT_MESSAGE_INTERRUPT_CAUSES)}"
                )
        elif interrupt_cause is not None:
            raise ValueError("interrupt_cause is only valid when finishReason='interrupt'")
        return _frame(
            AGUIEvent.text_message_end,
            run_id=run_id,
            ref_id=ref_id,
            gen_id=gen_id,
            messageId=message_id,
            finishReason=finish_reason,
            interrupt_cause=interrupt_cause,
        )

    # ── Reasoning (Not currently active) ──

    # @staticmethod
    # def reasoning_message_start(
    #     *,
    #     message_id: str,
    #     gen_id: int,
    #     run_id: str | None = None,
    #     ref_id: str | None = None,
    # ) -> dict[str, Any]:
    #     return _frame(
    #         AGUIEvent.reasoning_message_start,
    #         run_id=run_id,
    #         ref_id=ref_id,
    #         gen_id=gen_id,
    #         messageId=message_id,
    #     )

    # @staticmethod
    # def reasoning_message_content(
    #     *,
    #     message_id: str,
    #     gen_id: int,
    #     delta: str,
    #     run_id: str | None = None,
    #     ref_id: str | None = None,
    # ) -> dict[str, Any]:
    #     return _frame(
    #         AGUIEvent.reasoning_message_content,
    #         run_id=run_id,
    #         ref_id=ref_id,
    #         gen_id=gen_id,
    #         messageId=message_id,
    #         delta=delta,
    #     )

    # @staticmethod
    # def reasoning_message_end(
    #     *,
    #     message_id: str,
    #     gen_id: int,
    #     summary: str | None = None,
    #     run_id: str | None = None,
    #     ref_id: str | None = None,
    # ) -> dict[str, Any]:
    #     return _frame(
    #         AGUIEvent.reasoning_message_end,
    #         run_id=run_id,
    #         ref_id=ref_id,
    #         gen_id=gen_id,
    #         messageId=message_id,
    #         summary=summary,
    #     )

    @staticmethod
    def messages_snapshot(
        *,
        messages: list[dict[str, Any]],
        run_id: str | None = None,
        ref_id: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.messages_snapshot,
            run_id=run_id,
            ref_id=ref_id,
            messages=messages,
            session_id=session_id,
        )

    @staticmethod
    def step_started(
        *,
        step_name: str,
        run_id: str | None = None,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        node_id: str | None = None,
        parent_id: str | None = None,
        detail: str | None = None,
        operation: str | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.step_started,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            node_id=node_id,
            parent_id=parent_id,
            stepName=step_name,
            detail=detail,
            operation=operation,
        )

    @staticmethod
    def step_finished(
        *,
        step_name: str,
        run_id: str | None = None,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        node_id: str | None = None,
        parent_id: str | None = None,
        detail: str | None = None,
        status: str | None = None,
        operation: str | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.step_finished,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            node_id=node_id,
            parent_id=parent_id,
            stepName=step_name,
            detail=detail,
            status=status,
            operation=operation,
        )

    @staticmethod
    def step_error(
        *,
        step_name: str,
        message: str,
        run_id: str | None = None,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        node_id: str | None = None,
        parent_id: str | None = None,
        operation: str | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.step_error,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            node_id=node_id,
            parent_id=parent_id,
            stepName=step_name,
            message=message,
            operation=operation,
        )

    @staticmethod
    def tool_call_start(
        *,
        tool_call_id: str,
        tool_call_name: str,
        run_id: str | None = None,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        parent_id: str | None = None,
    ) -> dict[str, Any]:
        # A tool call IS a node — its node_id is the toolCallId, so it nests like
        # any other span (parent_id = the enclosing step/substep).
        return _frame(
            AGUIEvent.tool_call_start,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            node_id=tool_call_id,
            parent_id=parent_id,
            toolCallId=tool_call_id,
            toolCallName=tool_call_name,
        )

    @staticmethod
    def tool_call_args(
        *, tool_call_id: str, delta: str, run_id: str | None = None, ref_id: str | None = None
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.tool_call_args,
            run_id=run_id,
            ref_id=ref_id,
            node_id=tool_call_id,
            toolCallId=tool_call_id,
            delta=delta,
        )

    @staticmethod
    def tool_call_end(
        *, tool_call_id: str, run_id: str | None = None, ref_id: str | None = None
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.tool_call_end,
            run_id=run_id,
            ref_id=ref_id,
            node_id=tool_call_id,
            toolCallId=tool_call_id,
        )

    @staticmethod
    def tool_call_result(
        *,
        tool_call_id: str,
        content: Any,
        run_id: str | None = None,
        ref_id: str | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.tool_call_result,
            run_id=run_id,
            ref_id=ref_id,
            node_id=tool_call_id,
            toolCallId=tool_call_id,
            content=content,
        )

    @staticmethod
    def state_snapshot(
        *,
        snapshot: dict[str, Any],
        run_id: str | None = None,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        node_id: str | None = None,
    ) -> dict[str, Any]:
        """Full ``workflow_json`` — on run-start / reconnect / desync."""
        return _frame(
            AGUIEvent.state_snapshot,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            node_id=node_id,
            snapshot=snapshot,
        )

    @staticmethod
    def state_delta(
        *,
        delta: list[dict[str, Any]],
        run_id: str | None = None,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        node_id: str | None = None,
    ) -> dict[str, Any]:
        """RFC-6902 ops mutating the shared ``workflow_json`` (persisted in the log)."""
        return _frame(
            AGUIEvent.state_delta,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            node_id=node_id,
            delta=delta,
        )

    @staticmethod
    def custom(
        *,
        name: str,
        value: dict[str, Any],
        run_id: str | None = None,
        ref_id: str | None = None,
        workflow_id: str | None = None,
        node_id: str | None = None,
        parent_id: str | None = None,
        gen_id: int | None = None,
    ) -> dict[str, Any]:
        return _frame(
            AGUIEvent.custom,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            node_id=node_id,
            parent_id=parent_id,
            gen_id=gen_id,
            name=name,
            value=value,
        )

    @staticmethod
    def open_panel(
        *,
        component: str,
        mode: str,
        ref_id: str,
        workflow_id: str | None = None,
        run_id: str | None = None,
        panel_id: str | None = None,
        component_version: int = PANEL_CONTRACT_VERSION,
        props: dict[str, Any] | None = None,
        live_view: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Tell the FE which panel to open/flip — a stable semantic key + props.

        ``panel_id`` is stable per logical panel (defaults to ``ref_id``) so later
        STATE_DELTAs/flips target the same panel. Build→run = re-emit with the same
        ``panel_id`` and ``mode='run'`` (+ ``live_view`` for the runtime, M7).

        Validated against :data:`PANEL_REGISTRY` at emit time — an unknown key, bad
        mode, missing required prop, or live-view mismatch raises
        :class:`PanelContractError`. A ``fallback`` label (from the spec) always
        rides along so the FE can degrade if it can't render this key/version.
        """
        spec = validate_panel(component=component, mode=mode, props=props, live_view=live_view)
        panel: dict[str, Any] = {
            "panel_id": panel_id or ref_id,
            "component": component,
            "component_version": component_version,
            "mode": mode,
            "fallback": {"title": spec.title},
        }
        if props is not None:
            panel["props"] = props
        if live_view is not None:
            panel["live_view"] = live_view
        return _frame(
            AGUIEvent.custom,
            run_id=run_id,
            ref_id=ref_id,
            workflow_id=workflow_id,
            name="open_panel",
            value=panel,
        )


# Not currently active — the emitter already handles lifecycle via internal
# state. Kept for future agentic-span observability use cases.
#
# class SpanStack:
#     """OpenTelemetry-style nested span tracker.
#     ...
#     def __init__(self, run_id: str) -> None:
#         self._stack: list[str] = [run_id]
#     @property
#     def current(self) -> str:
#         return self._stack[-1]
#     @property
#     def parent(self) -> str | None:
#         return self._stack[-2] if len(self._stack) > 2 else None
#     @property
#     def depth(self) -> int:
#         return len(self._stack) - 1
#     def ids(self) -> dict[str, str | None]:
#         return {"node_id": self.current, "parent_id": self.parent}
#     def enter(self, node_id: str) -> str:
#         self._stack.append(node_id)
#         return node_id
#     def exit(self) -> None:
#         if len(self._stack) > 1:
#             self._stack.pop()
#     @contextmanager
#     def span(self, node_id: str) -> Iterator[str]:
#         self.enter(node_id)
#         try:
#             yield node_id
#         finally:
#             self.exit()
