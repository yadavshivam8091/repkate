"""Application settings. A single ``Settings`` object, loaded from environment / ``.env``. The"""

from __future__ import annotations

from functools import lru_cache
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from repkate_backend.shared.llm.config import LlmConfig, LlmProvider

AppEnv = Literal["local", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

QueueBackend = Literal["redis", "rabbitmq", "memory"]
NotificationBackend = Literal[
    "routing",
    "fake",
    "slack",
    "whatsapp",
    "sms",
    "smtp",
    "ses",
    "console",
]
StorageBackend = Literal["s3", "gcs", "local"]
SecretsBackend = Literal["vault", "kms", "env", "sealedbox"]
SchedulerBackend = Literal["postgresql_outbox"]
ConversationEngineBackend = Literal["fallback_engine", "conversation_engine_v1"]


class ChatAgentSettings(BaseModel):
    """One chat agent's model and caps. Anything unset keeps the chat's default."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    llm: LlmConfig | None = None
    #: Tried when `llm` fails: an outage, a rate limit, a timeout.
    fallback_llm: LlmConfig | None = None
    #: Seconds before one model call is abandoned.
    timeout_sec: float | None = None
    requests: int | None = None
    tool_calls: int | None = None
    history: int | None = None


class Settings(BaseSettings):
    """Typed application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        env_nested_delimiter="__",
    )

    # App
    app_env: AppEnv = "local"
    web_app_base_url: str = "http://localhost:3000"
    # The URL registered with each OAuth provider's developer console.
    # Set OAUTH_CONNECTION_CALLBACK_URL in prod (e.g. https://api.repkate.com/api/v1/connect/oauth/callback).
    oauth_connection_callback_url: str = "http://localhost:8000/api/v1/connect/oauth/callback"
    # Generic catalog-driven connector engine.  Per-provider OAuth client
    # values deliberately remain environment variables (e.g. GMAIL_CLIENT_ID),
    # not catalog data or Settings fields.
    connection_http_timeout_sec: float = 15.0
    #: Connector service — owns capability execution AND connection testing (the
    #: Activepieces piece declares what proves a credential, so we ask it).
    #: Self-hosted provider brand icons, one ``{provider}.png`` per provider.
    #: Served in preference to any catalog ``icon_url`` so no third-party CDN
    #: (e.g. Activepieces') is ever exposed to a browser.
    capability_icons_dir: str = "icons"
    connector_service_url: str = "http://localhost:8081"
    #: Presented as a bearer token on every connector-service call. Must equal that
    #: service's CONNECTOR_SERVICE_TOKEN or /v1 answers 401 and connection testing
    #: silently degrades to "untested". Default matches compose.local.yaml.
    connector_service_token: str | None = "local-connector-token-change-me"
    cors_allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    cors_allowed_origin_regex: str | None = r"http://(localhost|127\.0\.0\.1):[0-9]+"
    log_level: LogLevel = "INFO"
    log_json: bool = False
    #: Rotating file sink (in addition to console) so a crash/restart never loses the
    #: last run's log — set "" to disable.
    log_file: str = "logs/backend.log"
    #: Logfire project token (traces: LLM calls, HTTP, DB queries). Passed explicitly to
    #: logfire.configure() — pydantic-settings loads this from .env into Settings only,
    #: it does NOT also populate os.environ for logfire's own env lookup to see.
    logfire_token: str | None = None
    #: Send prompt and reply text to Logfire. Off by default: chats carry GSTIN, PAN, phones.
    logfire_capture_content: bool = False
    metrics_enabled: bool = True

    # Database (connection only; tables are defined per module)
    database_url: str = "postgresql+asyncpg://repkate:repkate@localhost:5432/repkate"
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout_sec: int = 30
    db_pool_recycle_sec: int = 1800

    # Swappable infrastructure selectors
    queue_backend: QueueBackend = "redis"
    queue_url: str = "redis://localhost:6379/0"
    queue_key_prefix: str = "repkate:local"
    queue_redis_max_connections: int = 20

    notification_backend: NotificationBackend = "console"
    #: The in-app bell. On by default: a notification nobody can see is worse
    #: than none, so this is opt-OUT.
    notification_inbox_enabled: bool = True
    notification_http_timeout_sec: float = 15.0
    notification_email_backend: Literal["smtp", "ses", "console"] = "console"
    notification_sms_backend: Literal["twilio", "console"] = "console"
    notification_whatsapp_backend: Literal["meta", "console"] = "console"
    notification_slack_backend: Literal["slack", "console"] = "console"

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_starttls: bool = True

    ses_region: str = "us-east-1"
    ses_from_email: str | None = None

    slack_bot_token: str | None = None
    whatsapp_access_token: str | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_graph_api_version: str = "v22.0"
    whatsapp_app_secret: str | None = None
    whatsapp_verify_token: str | None = None

    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_from_number: str | None = None
    twilio_callback_base_url: str | None = None

    storage_backend: StorageBackend = "local"
    storage_local_path: str = "./.artifacts"
    storage_s3_bucket: str = "repkate-local-artifacts"
    storage_s3_endpoint_url: str | None = None
    storage_s3_region: str = "us-east-1"
    storage_s3_access_key_id: str | None = None
    storage_s3_secret_access_key: str | None = None
    storage_s3_force_path_style: bool = True

    secrets_backend: SecretsBackend = "env"
    # Fernet key for env backend (dev only).
    secrets_encryption_key: str = ""
    # sealedbox backend (asymmetric): public key encrypts everywhere; private key
    # decrypts and is set ONLY in the sandbox runtime (omit in the backend → it can
    # encrypt but never decrypt). Both are base64-encoded PEM RSA keys.
    secrets_public_key: str = ""
    secrets_private_key: str = ""
    vault_addr: str | None = None
    vault_token: str | None = None
    vault_namespace: str | None = None
    vault_transit_mount: str = "transit"
    vault_transit_key: str = "repkate-credentials"
    kms_key_id: str | None = None
    kms_region: str = "us-east-1"

    # ---------------------------------------------------------------------------
    # Scheduler
    # ---------------------------------------------------------------------------
    scheduler_backend: SchedulerBackend = "postgresql_outbox"
    scheduler_poll_interval_sec: float = 1.0
    scheduler_outbox_poll_interval_sec: float = 0.25
    scheduler_claim_batch_size: int = 100
    scheduler_outbox_batch_size: int = 100
    scheduler_outbox_lease_sec: int = 30
    #: delivered outbox rows older than this are pruned (housekeeping); 0 disables.
    scheduler_outbox_retention_sec: int = 86_400

    # Runtime provisioning
    # Base env-file the docker provisioner loads for a launched runtime container
    # (storage/DBOS/LLM/browser config); per-workflow axes are overridden on top.
    runtime_workspace_root: str = "./.runtime-workspaces"
    runtime_api_token: str = "local-runtime-token-change-me"
    # Real runtime execution bridge (the "sandbox agent" dispatch path).
    #   "stub"     — inline StubExecutor (no container; instant fake completion).
    #   "dispatch" — publish a start_run command to the runtime's Redis command
    #                channel and await the container's reported result.
    # Temporal is the execution engine and its own durable queue, so there is no
    # second mode and nothing in front of it. A start that fails leaves the run
    # queued for the retry sweeper.
    temporal_target: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "workflow"
    #: How often the sweeper retries runs left queued by a Temporal outage.
    run_start_retry_interval_sec: int = 60
    # Redis URL the BACKEND uses to publish runtime commands (host-reachable).
    # The container claims from the same Redis over its own in-network URL.
    # MUST match the runtime worker's QUEUE_KEY_PREFIX so both address the same
    # Redis stream keys (worker default: "repkate-runtime:local").
    # How long the dispatch executor waits for a run's terminal result.
    # Allow FAKE connector side effects (log-and-succeed) + a stub "connected"
    # connection response, for dev/demo without real integrations. Default False =
    # fail closed (the runtime raises, the connection endpoint 404s) so a run never
    # claims a message was sent when it wasn't. Stamped into the container env as
    # ALLOW_SYNTHETIC_SIDE_EFFECTS so backend + runtime agree.
    runtime_synthetic_side_effects: bool = False
    # Default account browser policy attached to dispatched runs so a browser step
    # with an agent_goal (but no explicit per-step browser_policy) runs the agent
    # tier without each account first opting in. "stagehand" = deterministic recipe
    # (playwright) first, then the Stagehand agent (LLM) as fallback. "none" keeps
    # the fail-safe scripted-only default (agents only where explicitly configured).
    runtime_default_browser_engine: Literal["none", "stagehand", "browser_use"] = "stagehand"
    runtime_default_agent_allowed_origins: list[str] = Field(default_factory=lambda: ["*"])
    # Idle reaper for dispatch-provisioned containers: a per-workflow container is a
    # persistent daemon, so without a reaper they pile up (each holds a DB pool).
    # Reap a container whose workflow has no in-flight run and hasn't run within
    # this window. DEFAULT DISABLED (0): V1 decision is containers stay long-lived;
    # enable only in test/staging envs that want to reclaim idle containers.
    runtime_profile_encryption_key_b64: str = ""
    #: Shared key1 (inner Fernet layer) for CREDENTIAL connectors — the SAME key
    #: the runtime holds (CREDENTIAL_KEY1). For now the backend performs the key1
    #: seal on store; later the FE/Next.js server owns it so the backend never
    #: sees plaintext. OAuth/token-exchange creds are exempt (backend-managed, no
    #: key1 layer). Empty = credential connectors store plaintext (pre-fix,
    #: runtime-incompatible) — so this must be set for credential connectors to work.
    credential_key1: str = ""
    # workflow_provisioning_service: version-compat, retry, reconciler cadence, idle reap
    #: WHERE this node provisions (docker host / cluster id) — stored per runtime so
    #: deprovision/reconcile target the exact place. "local" = the ambient daemon.
    #: HITL gate TTL — a run left at an unanswered gate longer than this is
    #: terminally cancelled (→ RUN_CANCELLED) by the reaper. Default 24h.
    gate_ttl_sec: int = 86_400
    #: How often the gate reaper sweeps for expired gates.
    gate_reaper_interval_sec: int = 300
   
    # Stale running TTL
    stale_running_ttl_sec: int = 600
    #: Audit events for TERMINAL orchestration jobs older than this are pruned by the
    #: gate-reaper sweep (reuses that loop — no new worker). 0 disables event-audit prune.
    orchestration_event_retention_sec: int = 604_800
    #: Max audit rows the gate-reaper prunes per sweep (bounded, like the outbox prune).
    orchestration_event_prune_limit: int = 500
 
    run_queue_ttl_sec: int = 86_400

    # Workflow event streams (domain-event plane; see WORKFLOW_CHAT_STREAM_PLAN.md)
    #: HMAC secret for opaque live-stream topic ids — MUST be overridden in prod.
    workflow_stream_secret: str = "local-workflow-stream-secret-change-me"

    workflow_event_backend: Literal["memory", "redis"] = "memory"
    #: Required when backend == "redis" — no localhost default, so a misconfigured
    #: deployment fails loud at startup instead of connecting to the wrong place.
    workflow_event_redis_url: str | None = None
    workflow_event_channel_prefix: str = "wf:event:"

    # Conversation push
    conversation_push_base_url: str = "http://127.0.0.1:8000"
    push_backend: Literal["memory", "redis"] = "memory"
    #: Required when push_backend == "redis" — no localhost default, so a
    #: misconfigured deployment fails loud instead of connecting to the wrong place.
    push_redis_url: str | None = None
    push_redis_channel_prefix: str = "conv:push:"
    conversation_retention_enabled: bool = True
    
    conversation_frame_keep_last_n: int = 200
    #: Frames older than this are eligible for prune; 0 = no TTL guard (keep-last-N only).
    conversation_frame_retention_sec: int = 604_800
    #: How often the retention worker sweeps.
    conversation_retention_interval_sec: int = 3600
    #: Max frames deleted per sweep (bounded, like the scheduler-outbox prune).
    conversation_retention_prune_limit: int = 500

    # Conversation clients
    conversation_use_mock_clients: bool = True
    metadata_service_url: str = "http://localhost:8000"
    authoring_service_url: str = "http://localhost:8000"
    interaction_service_url: str = "http://localhost:8000"

    # Conversation engine
    conversation_engine_backend: ConversationEngineBackend = "fallback_engine"
    # Engine to degrade to when the primary engine/provider errors or is unconfigured.
    conversation_engine_fallback: Literal["fallback_engine", "none"] = "fallback_engine"
    conversation_llm: LlmConfig = Field(
        default_factory=lambda: LlmConfig(
            provider=LlmProvider.OPENAI,
            model="gpt-4.1",
        )
    )
    conversation_message_window: int = 20
    
    conversation_busy_policy: str = "block"

    conversation_reasoning_effort: str | None = "low"

    # Chat turn limits. A RUNNING claim older than this is a crashed turn and may be taken over.
    conversation_turn_stale_after_sec: int = 600
    # Per agent leg: model requests and tool calls before pydantic-ai stops the run.
    conversation_request_limit: int = 20
    conversation_tool_calls_limit: int = 30
    # Pieces one approved app plan may build in a single turn.
    conversation_max_build_parts: int = 12
    # Ask before building each next part of an app plan, showing what it will do.
    conversation_confirm_next_part: bool = True
    # Per chat agent, by name (intent, kind, information, workflow_authoring,
    # agent_workflow_authoring, app_authoring): its model, fallback, timeout and caps,
    # e.g. CONVERSATION_AGENTS__APP_AUTHORING__TOOL_CALLS=60.
    conversation_agents: dict[str, ChatAgentSettings] = Field(default_factory=dict)
    # What every chat agent falls back to when its own model fails; none by default.
    conversation_fallback_llm: LlmConfig | None = None
    # Request body and message text caps for a chat POST.
    conversation_max_request_bytes: int = 256_000
    conversation_max_message_chars: int = 8_000
    # Seconds before a model HTTP call is abandoned.
    llm_request_timeout_sec: float = 120.0

    authoring_llm: LlmConfig = Field(
        default_factory=lambda: LlmConfig(
            provider=LlmProvider.OPENAI_RESPONSES,
            model="gpt-5.6-luna",
            reasoning_effort="low",
        )
    )

    # Workflow builder (composer + provisioning)
    # When False, only template/portal-pack/cache compose paths run (no LLM).
    builder_use_llm: bool = False
    builder_recipe_cache_enabled: bool = False

    # Workflow orchestration composer (LLM-backed, pydantic-ai).
    composer_use_llm: bool = True
    composer_llm: LlmConfig = Field(
        default_factory=lambda: LlmConfig(
            provider=LlmProvider.OPENROUTER,
            model="nvidia/nemotron-3-ultra-550b-a55b:free",
        )
    )
    composer_validation_max_iterations: int = Field(default=3, ge=1, le=10)

    # Test-only escape hatch. Production and local end-to-end runs provision the
    # configured Docker/Kubernetes runtime through workflow_provisioning_service.

    # ---------------------------------------------------------------------------
    # Auth — JWT access/refresh tokens
    # ---------------------------------------------------------------------------
    jwt_secret_key: str = "change-me-in-production-use-at-least-32-random-chars"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    # Grace window for refresh-token rotation. Rotation is single-use (the old token
    # is revoked as a new pair is issued), but browsers fire several requests at once
    # near access-token expiry — each tries to refresh with the SAME token. Without a
    # grace window the first rotation wins and the rest see "revoked" → forced logout.
    # A token revoked within this window is treated as a benign concurrent refresh and
    # reissued instead of rejected. Keep it small (seconds) so true reuse still fails.
    refresh_token_reuse_grace_seconds: int = 30
    pii_crypto_key: str = "local-pii-crypto-key-change-me-before-production"

    # ---------------------------------------------------------------------------
    # Auth — OAuth2 providers (None = provider disabled)
    # The redirect URI is the frontend callback URL registered with each provider.
    # ---------------------------------------------------------------------------
    oauth_redirect_uri: str = "http://localhost:3000/auth/callback"

    google_client_id: str | None = None
    google_client_secret: str | None = None

    microsoft_client_id: str | None = None
    microsoft_client_secret: str | None = None

    # Apple: JWT client secret generated from a .p8 private key.
    # Store the full PEM content; escape newlines as \n in env var.
    apple_client_id: str | None = None
    apple_team_id: str | None = None
    apple_key_id: str | None = None
    apple_private_key: str | None = None

    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    @field_validator("conversation_engine_backend", mode="before")
    @classmethod
    def normalize_conversation_engine_backend(cls, value: object) -> object:
        if not isinstance(value, str):
            return value

        aliases = {
            "fake": "fallback_engine",
            "fake_engine": "fallback_engine",
            "fallback_engine": "fallback_engine",
            "langgraph": "conversation_engine_v1",
            "conversation_engine_v1": "conversation_engine_v1",
            "conversion_engine_v1": "conversation_engine_v1",
        }
        return aliases.get(value.strip().lower(), value)

    @model_validator(mode="after")
    def _apply_conversation_reasoning_effort(self) -> Settings:
        """Fold `conversation_reasoning_effort` into `conversation_llm`.

        Done once here rather than at each call site so every conversation agent
        gets it through the provider (`resolve_adapter` turns it into
        provider-appropriate model settings), and no agent re-derives it.
        An effort set explicitly on `conversation_llm` wins — the dedicated field is
        the convenient default, not an override. Skipped entirely for providers
        where reasoning effort is not a concept (Anthropic/Gemini/Grok), so their
        config doesn't carry a field that can never apply.
        """
        from repkate_backend.shared.llm.factory import supports_reasoning_effort

        if not supports_reasoning_effort(self.conversation_llm.provider):
            return self
        if self.conversation_reasoning_effort and not self.conversation_llm.reasoning_effort:
            object.__setattr__(
                self,
                "conversation_llm",
                self.conversation_llm.model_copy(
                    update={"reasoning_effort": self.conversation_reasoning_effort}
                ),
            )
        return self

    @model_validator(mode="after")
    def _refuse_local_defaults_outside_local(self) -> Settings:
        """Outside ``local``, a still-default secret stops the process.

        Every value below is convenient in development and dangerous in
        production, and each one previously failed SILENTLY: a missing
        ``DATABASE_URL`` connected to localhost, and a missing
        ``RUNTIME_API_TOKEN`` left the credential-resolve endpoint guarded by a
        string that is committed to this repository.

        Refusing to boot is the whole point — a config mistake should be a
        crash on deploy, not a breach discovered later.
        """
        if self.app_env == "local":
            return self

        problems = [
            f"  {field}: still set to its local default"
            for field, default in _LOCAL_ONLY_DEFAULTS.items()
            if getattr(self, field, None) == default
        ]
        problems += [
            f"  {field}: must not be empty outside local"
            for field in _REQUIRED_OUTSIDE_LOCAL
            if not getattr(self, field, None)
        ]
        # NOTE: `secrets_backend` is deliberately NOT checked here. The Literal
        # offers vault/kms/sealedbox, but nothing reads the field — the vault
        # uses Fernet unconditionally (key2 via SECRETS_ENCRYPTION_KEY, key1 via
        # CREDENTIAL_KEY1). Rejecting "env" would pass once an operator set
        # SECRETS_BACKEND=sealedbox while changing nothing, which is worse than
        # no check: it reads as "the backend can no longer decrypt credentials"
        # when the backend still can. Check the keys that actually exist.

        if problems:
            raise ValueError(
                f"app_env={self.app_env} but insecure defaults are still in place:\n"
                + "\n".join(problems)
                + "\nSet these explicitly, or run with APP_ENV=local."
            )
        return self


#: field -> the local default that must not survive a real deployment. Values
#: are duplicated from the field declarations on purpose: this list is a
#: security control, so changing a default must break this test-covered map
#: rather than quietly widen what is allowed through.
_LOCAL_ONLY_DEFAULTS: Final[dict[str, str]] = {
    "database_url": "postgresql+asyncpg://repkate:repkate@localhost:5432/repkate",
    "queue_url": "redis://localhost:6379/0",
    "temporal_target": "localhost:7233",
    "jwt_secret_key": "change-me-in-production-use-at-least-32-random-chars",
    "runtime_api_token": "local-runtime-token-change-me",
    "connector_service_token": "local-connector-token-change-me",
    "workflow_stream_secret": "local-workflow-stream-secret-change-me",
    "pii_crypto_key": "local-pii-crypto-key-change-me-before-production",
}

#: Empty is the "off" value for these, and off means the credential vault
#: cannot function: key2 (SECRETS_ENCRYPTION_KEY) is the storage layer and key1
#: (CREDENTIAL_KEY1) is the layer the runtime opens. These are the keys that
#: actually protect customer credentials — `secrets_backend` names alternatives
#: that are not implemented.
_REQUIRED_OUTSIDE_LOCAL: Final[tuple[str, ...]] = (
    "credential_key1",
    "secrets_encryption_key",
)


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()
