"""Framework-independent deterministic browser execution kernel."""

from .agent import AgentBrowserPort, BrowserTransitionPort
from .automation import (
    BrowserAutomationPort,
    BrowserResourceLimitExceeded,
    DownloadedFile,
    ExtractResult,
    StepOutcome,
)
from .classifier import BrowserFailureClassifier
from .engine import (
    BrowserRecipeExecutor,
    BudgetExceeded,
    ExecutionResult,
    ExecutionStatus,
)
from .evidence import EvidenceStorePort, PostconditionUnmet, verify_postconditions
from .firewall import (
    Firewall,
    InputValidationError,
    SecretResolutionError,
    SecretVaultPort,
    TotpPort,
)
from .hitl import HitlCoordinator, ResumeConditionUnmet, TakeoverTimeout
from .journal import JournalCorruption, RecipeStepJournal
from .ports import BrowserSessionProviderPort, LiveViewPort
from .profile import (
    ProfileArchiverPort,
    ProfileLeaseError,
    ProfileLeasePort,
    ProfileManager,
    ProfileStorePort,
)
from .redaction import REDACTION_POLICY_VERSION, redact, redact_text
from .router import BrowserExecutionRouter, BrowserStrategyUnavailable
from .session import BrowserSessionManager
from .transitions import BrowserTransitionJournal

__all__ = [
    "REDACTION_POLICY_VERSION",
    "redact",
    "redact_text",
    "BrowserAutomationPort",
    "AgentBrowserPort",
    "BrowserFailureClassifier",
    "BrowserExecutionRouter",
    "BrowserRecipeExecutor",
    "BrowserResourceLimitExceeded",
    "BrowserSessionManager",
    "BrowserSessionProviderPort",
    "BrowserStrategyUnavailable",
    "BrowserTransitionPort",
    "BrowserTransitionJournal",
    "BudgetExceeded",
    "DownloadedFile",
    "EvidenceStorePort",
    "ExecutionResult",
    "ExecutionStatus",
    "ExtractResult",
    "Firewall",
    "HitlCoordinator",
    "InputValidationError",
    "JournalCorruption",
    "LiveViewPort",
    "PostconditionUnmet",
    "ProfileArchiverPort",
    "ProfileLeaseError",
    "ProfileLeasePort",
    "ProfileManager",
    "ProfileStorePort",
    "RecipeStepJournal",
    "ResumeConditionUnmet",
    "SecretResolutionError",
    "SecretVaultPort",
    "StepOutcome",
    "TakeoverTimeout",
    "TotpPort",
    "verify_postconditions",
]
