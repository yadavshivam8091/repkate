"""Typed capability failures and their recovery verbs.

These errors are a contract: capability implementations raise them and the
runtime walker decides the recovery action without knowing a provider.
"""

from __future__ import annotations

from enum import StrEnum


class RecoveryVerb(StrEnum):
    RETRY = "retry"
    FAIL = "fail"
    GATE = "gate"
    HEAL = "heal"
    VERIFY_THEN_RETRY = "verify_then_retry"


class EngineError(Exception):
    """Base: every portable capability failure declares how to recover."""

    verb: RecoveryVerb = RecoveryVerb.FAIL
    gate_kind: str | None = None
    retryable: bool = False


class TransientError(EngineError):
    verb = RecoveryVerb.RETRY
    retryable = True


class RetryAfterError(TransientError):
    """A transient provider response that supplies a minimum retry delay."""

    def __init__(self, message: str, *, retry_after_seconds: float) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class PermanentError(EngineError):
    """Invalid workflow, configuration, or input; retrying cannot help."""


class BusinessRuleFailedError(EngineError):
    """An external system returned a valid business-level refusal."""


class CredentialMissingError(EngineError):
    verb = RecoveryVerb.GATE
    gate_kind = "credentials"


class PermissionDeniedError(EngineError):
    verb = RecoveryVerb.GATE
    gate_kind = "reconnect"


class HumanInputRequiredError(EngineError):
    verb = RecoveryVerb.GATE
    gate_kind = "user"


class HumanVerificationRequiredError(EngineError):
    verb = RecoveryVerb.GATE
    gate_kind = "verify"


class CaptchaRequiredError(EngineError):
    verb = RecoveryVerb.GATE
    gate_kind = "takeover"


class BrowserSiteChangedError(EngineError):
    verb = RecoveryVerb.HEAL


class ExternalSideEffectUnknownError(EngineError):
    """A side effect may have landed; verify it before retrying."""

    verb = RecoveryVerb.VERIFY_THEN_RETRY


class ExecutorNotAvailable(EngineError):
    """A plan references an executor that this image does not ship."""
