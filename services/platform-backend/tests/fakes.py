"""In-memory fakes for the infrastructure ports.

Unit tests inject these instead of real adapters so domain logic is testable
with zero infrastructure. Each fake structurally satisfies its port Protocol.
Bodies are filled in alongside the first real tests.
"""

from __future__ import annotations

import itertools
from types import SimpleNamespace
from typing import Any

from repkate_backend.modules.notification_service.ports import (
    NotificationProviderRequest,
    NotificationProviderResult,
)


class FakeQueue:
    """In-memory ``QueuePort`` for tests."""

    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any]]] = []
        self._published_with_keys: dict[tuple[str, str], str] = {}
        self._message_counter = itertools.count(1)
        self.raise_on_publish: Exception | None = None

    async def publish(self, stream: str, message: dict[str, Any], idempotency_key: str) -> str:
        if self.raise_on_publish is not None:
            raise self.raise_on_publish

        dedupe_key = (stream, idempotency_key)
        existing = self._published_with_keys.get(dedupe_key)
        if existing is not None:
            return existing

        message_id = f"fake-{next(self._message_counter)}"
        self.published.append((stream, message))
        self._published_with_keys[dedupe_key] = message_id
        return message_id

    async def claim(
        self, stream: str, group: str, consumer: str, lease_sec: int
    ) -> dict[str, Any] | None:
        raise NotImplementedError

    async def ack(self, stream: str, message_id: str) -> bool:
        raise NotImplementedError

    async def renew_lease(self, stream: str, message_id: str, lease_sec: int) -> bool:
        raise NotImplementedError

    async def retry(self, stream: str, message_id: str, reason: str) -> bool:
        raise NotImplementedError

    async def deadletter(self, stream: str, message_id: str, reason: str) -> bool:
        raise NotImplementedError


class FakeNotifier:
    """Deterministic in-memory ``NotificationProviderPort`` for tests."""

    def __init__(self) -> None:
        self.sent: list[NotificationProviderRequest] = []

    async def send(self, request: NotificationProviderRequest) -> NotificationProviderResult:
        self.sent.append(request)
        return NotificationProviderResult(
            message_reference=f"fake:{request.channel.value}:{request.delivery_id}"
        )


class FakeStorage:
    """In-memory ``StoragePort`` for tests."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str:
        raise NotImplementedError

    async def get(self, key: str) -> bytes:
        raise NotImplementedError

    async def presign(self, key: str, expires_sec: int) -> str:
        raise NotImplementedError

    async def delete(self, key: str) -> bool:
        raise NotImplementedError


class FakeSecrets:
    """In-memory ``SecretsPort`` for tests."""

    async def encrypt(self, plaintext: bytes, *, key_id: str | None = None) -> str:
        raise NotImplementedError

    async def decrypt(self, ciphertext_ref: str) -> bytes:
        raise NotImplementedError

    async def rotate(self, ciphertext_ref: str) -> str:
        raise NotImplementedError


# ── run execution ─────────────────────────────────────────────────────────


class StubExecutor:
    """Completes a run inline without touching Temporal.

    This used to be a production executor, which meant a run could report
    "completed" having done nothing. It is a TEST DOUBLE only — production has
    exactly one executor, and it starts a real workflow.
    """

    def __init__(self, *, fail: bool = False) -> None:
        self._fail = fail

    async def execute(self, spec: Any, *, emit: Any) -> Any:
        from repkate_backend.modules.workflow_service.runs.ports import ExecutionResult
        from repkate_backend.shared.streaming.agui import builders

        await emit(
            builders.step_started(
                step_name="execute",
                run_id=spec.run_id,
                ref_id=spec.ref_id,
                workflow_id=spec.workflow_id,
                detail="Executing workflow (stub).",
            )
        )
        if self._fail:
            # Close the span like the real executor does; a fake that leaves the
            # step "running" would have hidden that bug rather than caught it.
            await emit(
                builders.step_finished(
                    step_name="execute",
                    run_id=spec.run_id,
                    ref_id=spec.ref_id,
                    workflow_id=spec.workflow_id,
                    status="failed",
                )
            )
            return ExecutionResult(
                status="failed",
                error={"code": "stub_error", "message": "Stub executor failure."},
            )
        await emit(
            builders.step_finished(
                step_name="execute",
                run_id=spec.run_id,
                ref_id=spec.ref_id,
                workflow_id=spec.workflow_id,
            )
        )
        return ExecutionResult(
            status="completed",
            outputs=[
                {
                    "kind": "report",
                    "label": "Stub output",
                    "storage_ref": f"stub://runs/{spec.run_id}/output.json",
                }
            ],
            summary={"steps": 1, "note": "stub execution"},
        )


# ── Chat agents (conversation_service_v1) ──


class FakeModelProvider:
    """``LlmModelPort`` over one pydantic-ai test model (TestModel, FunctionModel)."""

    def __init__(self, model: Any, settings: dict[str, Any] | None = None) -> None:
        self._model = model
        self._settings = settings

    @property
    def model_id(self) -> str:
        return "test"

    def get_model(self) -> Any:
        return self._model

    def get_model_settings(self) -> dict[str, Any] | None:
        return self._settings


class NullCapabilityPort:
    """A capability catalog that finds nothing."""

    async def fetch_schema(self, intent_type: str) -> None:
        return None

    async def find_capabilities(self, query: str, *, limit: int = 8) -> list[Any]:
        return []

    async def check_availability(self, capability_ref: str) -> dict[str, Any]:
        return {}

    async def search_providers(self, query: str) -> list[dict[str, Any]]:
        return []


class FakeCatalog:
    """CapabilityCatalogService: every document validates, unless given `errors`."""

    def __init__(self, errors: list[Any] | None = None) -> None:
        self._errors = errors or []

    async def validate_workflow(self, document: Any) -> Any:
        return SimpleNamespace(errors=self._errors)

    async def get_action(self, capability_ref: str) -> None:
        # No catalog entry: a question falls back to generic wording.
        return None

    async def schema_property(self, workflow: Any, *, op_id: str, field: str) -> dict[str, Any]:
        return {}


class RecordingApps:
    """WorkflowAppService: records each attach, or refuses them all (`fail`)."""

    def __init__(self, *, fail: bool = False) -> None:
        self._fail = fail
        self.sections: list[tuple[str, str | None, str]] = []
        self.created_apps: list[Any] = []
        #: Planned section ids by lowercase name, for `bind_planned_section`.
        self.planned: dict[str, str] = {}
        self.bound: list[tuple[str, str, str]] = []
        self.archived: list[str] = []
        self.replaced: tuple[str, list[str]] | None = None

    def _refuse(self) -> None:
        if self._fail:
            raise RuntimeError("app service down")

    async def add_section(self, app_id, body, *, account_id, caller, role, can_manage):
        self._refuse()
        self.sections.append((app_id, body.workflow_id, body.name))

    async def create_app(self, body, *, account_id, caller):
        self._refuse()
        self.created_apps.append(body)
        return SimpleNamespace(id="app_new")

    async def replace_planned_sections(self, app_id, sections, *, account_id, caller):
        self._refuse()
        self.replaced = (app_id, [section.name for section in sections])

    async def archive_app(self, app_id, *, account_id, caller):
        self.archived.append(app_id)

    async def bind_planned_section(self, app_id, *, section_name, workflow_id, account_id, caller):
        self._refuse()
        section_id = self.planned.get(section_name.lower())
        if section_id is None:
            return None
        self.bound.append((app_id, section_id, workflow_id))
        return section_id
