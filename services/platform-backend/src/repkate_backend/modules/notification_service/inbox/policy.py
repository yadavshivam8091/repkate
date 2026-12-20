"""Which notification goes where — the one place routing is decided.

A kind is declared once, here, with its severity and the channels it fans out
to. Adding a notification is a row in this table; muting a channel in an
environment is a setting. Nothing else in the codebase branches on kind.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import NotificationChannel
from .models import NotificationSeverity


@dataclass(frozen=True)
class NotificationPolicy:
    severity: NotificationSeverity
    #: Outbound channels beyond the inbox. The inbox always gets the item —
    #: that is what makes it the source of truth rather than a side effect.
    channels: tuple[NotificationChannel, ...] = ()
    #: False for things a user must not be able to silence (OTP, billing).
    mutable: bool = True
    #: Repeats merge while unread. Off for items that are individually
    #: actionable — collapsing two different approvals would lose one.
    collapsible: bool = True


_EMAIL = (NotificationChannel.email,)
_URGENT = (NotificationChannel.email, NotificationChannel.whatsapp)

#: Unknown kinds fall back to this rather than raising: a new event should show
#: up in the bell, not break the run that emitted it.
DEFAULT_POLICY = NotificationPolicy(severity=NotificationSeverity.failure, channels=())

POLICIES: dict[str, NotificationPolicy] = {
    # ── a run is stopped until a human answers ────────────────────────────
    "hitl.approval": NotificationPolicy(
        NotificationSeverity.action_required, _EMAIL, collapsible=False
    ),
    "hitl.otp": NotificationPolicy(
        # Time-critical and unmutable: an OTP nobody sees is a failed run.
        NotificationSeverity.action_required, _URGENT, mutable=False, collapsible=False
    ),
    "hitl.credential_request": NotificationPolicy(
        NotificationSeverity.action_required, _EMAIL, collapsible=False
    ),
    "hitl.guided_login": NotificationPolicy(
        NotificationSeverity.action_required, _EMAIL, collapsible=False
    ),
    "hitl.browser_takeover": NotificationPolicy(
        NotificationSeverity.action_required, _URGENT, collapsible=False
    ),
    "hitl.input_required": NotificationPolicy(
        NotificationSeverity.action_required, _EMAIL, collapsible=False
    ),
    # ── something broke ───────────────────────────────────────────────────
    "run.failed": NotificationPolicy(NotificationSeverity.failure, _EMAIL),
    "run.expired": NotificationPolicy(NotificationSeverity.failure, _EMAIL),
    "run.skipped": NotificationPolicy(NotificationSeverity.failure, ()),
    "connection.broken": NotificationPolicy(NotificationSeverity.failure, _EMAIL),
    "deploy.failed": NotificationPolicy(NotificationSeverity.failure, _EMAIL),
    # ── informational ─────────────────────────────────────────────────────
    "run.completed": NotificationPolicy(NotificationSeverity.success, ()),
    "deploy.promoted": NotificationPolicy(NotificationSeverity.success, ()),
    # ── account ───────────────────────────────────────────────────────────
    "account.member_invited": NotificationPolicy(NotificationSeverity.account, _EMAIL),
    "billing.limit_reached": NotificationPolicy(
        NotificationSeverity.account, _EMAIL, mutable=False
    ),
}


def policy_for(kind: str) -> NotificationPolicy:
    return POLICIES.get(kind, DEFAULT_POLICY)


@dataclass(frozen=True)
class InboxConfig:
    """Environment switches. Off by default is wrong for an inbox — a missing
    notification is invisible — so everything is on unless disabled."""

    enabled: bool = True
    #: Channels allowed in this environment. A policy may name a channel that
    #: is switched off here; the inbox item is still created.
    channels: frozenset[NotificationChannel] = field(
        default_factory=lambda: frozenset(NotificationChannel)
    )

    def fanout(self, policy: NotificationPolicy) -> tuple[NotificationChannel, ...]:
        return tuple(channel for channel in policy.channels if channel in self.channels)
