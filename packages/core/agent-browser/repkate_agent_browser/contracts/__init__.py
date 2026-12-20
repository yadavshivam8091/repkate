"""Portable browser contracts shared by browser hosts and workers."""

from .conditions import Condition, ConditionKind, ExtractKind, ExtractOp
from .environment import BrowserEnvironment, BrowserLaunchOptions, BrowserViewport
from .evidence import ArtifactRef, EvidenceRef
from .execution import (
    AgentActionTrace,
    AgentBrowserGoal,
    AgentBrowserResult,
    AgentSideEffectPolicy,
    AgentUsage,
    BrowserExecutionMode,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
    BrowserStrategyTransition,
    ObservedAction,
)
from .failures import BrowserFailureClass, PortalMarkers
from .healing import (
    HealCandidate,
    HealConsent,
    HealModelPolicy,
    HealProviderAttestation,
    SanitizationReport,
    SanitizedHealRequest,
    SelectorProposal,
)
from .hitl import BrowserGateRequest, BrowserTakeoverGrant
from .journal import JournalRecord, JournalStatus
from .profile import ProfileLease, ProfileSaveResult, ProfileSnapshotMeta
from .recipe import (
    DownloadTrigger,
    RecipeBody,
    RecipeBudgets,
    RecipeEnvelope,
    RecipePin,
    RecipeStatus,
    RecipeStep,
    ScreenshotPolicy,
    StepMethod,
)
from .selectors import SelectorObject, SelectorStrategy
from .session import BrowserRunSession, BrowserSessionRequest, LiveViewSession
from .values import (
    InputRef,
    LiteralValue,
    SecretDecl,
    SecretKind,
    SecretRef,
    ValueRef,
)

__all__ = [
    "ArtifactRef",
    "AgentActionTrace",
    "AgentBrowserGoal",
    "AgentBrowserResult",
    "AgentSideEffectPolicy",
    "AgentUsage",
    "BrowserEnvironment",
    "BrowserExecutionMode",
    "BrowserFailureClass",
    "BrowserGateRequest",
    "BrowserFallbackPolicy",
    "BrowserLaunchOptions",
    "BrowserRunSession",
    "BrowserSessionHandle",
    "BrowserSessionRequest",
    "BrowserTakeoverGrant",
    "BrowserStrategy",
    "BrowserStrategyTransition",
    "BrowserViewport",
    "Condition",
    "ConditionKind",
    "DownloadTrigger",
    "EvidenceRef",
    "ExtractKind",
    "ExtractOp",
    "HealCandidate",
    "HealConsent",
    "HealModelPolicy",
    "HealProviderAttestation",
    "InputRef",
    "JournalRecord",
    "JournalStatus",
    "LiteralValue",
    "LiveViewSession",
    "ObservedAction",
    "PortalMarkers",
    "ProfileLease",
    "ProfileSaveResult",
    "ProfileSnapshotMeta",
    "SanitizationReport",
    "SanitizedHealRequest",
    "SelectorProposal",
    "RecipeBody",
    "RecipeBudgets",
    "RecipeEnvelope",
    "RecipePin",
    "RecipeStatus",
    "RecipeStep",
    "ScreenshotPolicy",
    "SecretDecl",
    "SecretKind",
    "SecretRef",
    "SelectorObject",
    "SelectorStrategy",
    "StepMethod",
    "ValueRef",
]
