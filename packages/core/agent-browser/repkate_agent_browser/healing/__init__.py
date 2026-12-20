"""Policy-governed browser selector healing (rev 4 §9)."""

from .policy import HealNotPermitted, check_permitted
from .ports import HealModelUnavailable, SelectorHealerPort
from .proposal import ProposalRejected, parse_proposal
from .sanitizer import REDACTION_POLICY_VERSION, sanitize
from .service import AuditSink, HealOutcome, HealService

__all__ = [
    "REDACTION_POLICY_VERSION",
    "AuditSink",
    "HealModelUnavailable",
    "HealNotPermitted",
    "HealOutcome",
    "HealService",
    "ProposalRejected",
    "SelectorHealerPort",
    "check_permitted",
    "parse_proposal",
    "sanitize",
]
