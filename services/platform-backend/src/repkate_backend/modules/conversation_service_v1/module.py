"""Conversation Service V1 module assembly. The sole conversation service — mounted in `main.py`'s `MODULES` list, at"""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule
from repkate_backend.core.config import ChatAgentSettings
from repkate_backend.core.logging import get_logger
from repkate_backend.shared.llm import AgentModelAdapter, resolve_adapter

from .agents.intent import IntentAgent
from .agents.kind import KindClassifier
from .agents.limits import Limits
from .agents.registry import AGENTS
from .api.router import router
from .chat_engine.orchestrator import Orchestrator
from .repository import ConversationRepository
from .services.conversation_service import ConversationService

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

log = get_logger(__name__)

#: Agents that default to the authoring model; the rest use the conversation one.
_AUTHORING = {"kind", "workflow_authoring", "agent_workflow_authoring", "app_authoring"}


def _model(settings: Settings, name: str) -> AgentModelAdapter:
    """An agent's model: its own if set, else its default; plus timeout and fallback."""
    own = settings.conversation_agents.get(name, ChatAgentSettings())
    default = settings.authoring_llm if name in _AUTHORING else settings.conversation_llm
    fallback = own.fallback_llm or settings.conversation_fallback_llm
    return AgentModelAdapter(
        resolve_adapter(own.llm or default, caller=f"conversation_v1_{name}"),
        fallback=(
            resolve_adapter(fallback, caller=f"conversation_v1_{name}_fallback")
            if fallback else None
        ),
        timeout_sec=own.timeout_sec,
    )


def _limits(settings: Settings, name: str) -> Limits:
    own = settings.conversation_agents.get(name, ChatAgentSettings())
    return Limits(
        requests=own.requests or settings.conversation_request_limit,
        tool_calls=own.tool_calls or settings.conversation_tool_calls_limit,
        history=own.history or settings.conversation_message_window,
    )


class ConversationServiceV1Module(BaseModule):
    name = "conversation_service_v1"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._repository = ConversationRepository(session_factory)
        # The one place agents get their model and caps; they never read settings.
        if unknown := set(settings.conversation_agents) - {"intent", "kind", *AGENTS}:
            raise ValueError(f"conversation_agents names no agent: {', '.join(sorted(unknown))}")
        self._intent_agent = IntentAgent(_model(settings, "intent"), _limits(settings, "intent"))
        # The AUTHORING model, not the conversation one. On the eval it is
        # perfect on every unambiguous case and makes zero false-agent errors:
        # everything it gets wrong, it gets wrong toward `workflow`, which is
        # the direction the user can see on the canvas and correct in a
        # sentence. That asymmetry is worth more here than raw accuracy.
        self._kind_classifier = KindClassifier(_model(settings, "kind"))
        self._orchestrator = Orchestrator({
            name: agent(_model(settings, name), _limits(settings, name))
            for name, agent in AGENTS.items()
        })
        # A piece composed inside an app chat is delegated to the kind's own
        # author (workflow or assistant), chosen by the same classifier the
        # workflow rail uses — wired here because both must exist first.
        self._orchestrator.kind_classifier = self._kind_classifier

    def register(self, app: FastAPI) -> None:
        app.state._conversation_v1_repository = self._repository
        app.state._conversation_repository = self._repository
        app.state._intent_agent = self._intent_agent
        app.state._orchestrator = self._orchestrator
        # Capability catalog is registered by WorkflowServiceModule earlier in
        # MODULES; read whatever is already there (None if this module somehow
        # registers first — the capability tools degrade to "no matches" rather
        # than crash).
        catalog_service = getattr(app.state, "_runtime_catalog_service", None)
        # Workflow read/save for the authoring agent's tools — the shared
        # WorkflowAdapter registered by WorkflowApiServiceModule (definition/).
        workflow_port = getattr(app.state, "_workflow_adapter", None)
        app.state._conversation_v1_service = ConversationService(
            self._repository,
            intent_agent=self._intent_agent,
            kind_classifier=self._kind_classifier,
            orchestrator=self._orchestrator,
            catalog_service=catalog_service,
            workflow_port=workflow_port,
            # Lazy on purpose: WorkflowAppServiceModule registers AFTER this
            # module, so its repository does not exist yet — resolved per turn,
            # and app-scoped facts degrade to "no app" rather than crash.
            app_repository=lambda: getattr(app.state, "_workflow_app_repository", None),
            app_service=lambda: getattr(app.state, "_workflow_app_service", None),
        )
        # Every port the agents' tools call through, checked at startup.
        self._ports = lambda: {
            "capability catalog": catalog_service,
            "workflow store": workflow_port,
            "app repository": getattr(app.state, "_workflow_app_repository", None),
            "app service": getattr(app.state, "_workflow_app_service", None),
        }
        app.include_router(router)
        log.info("conversation_service_v1_registered", source=__file__)

    async def startup(self) -> None:
        # Fail at boot, not mid-chat: an unwired port makes the tools quietly find nothing.
        if missing := [name for name, port in self._ports().items() if port is None]:
            raise RuntimeError(f"conversation_service_v1 ports not wired: {', '.join(missing)}")
