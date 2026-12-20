"""The interaction contract: what a surface may ask a user, in one place. `items` — ClarificationItem, the one shape for a value the user supplies."""


from __future__ import annotations

from .cards import (
    InteractionCard,
    InteractionKind,
    clarification,
    execution,
    plan_approval,
)
from .items import ClarificationItem
from .requirements import (
    from_connection,
    from_declared_input,
    from_missing_param,
    in_answer_order,
)

__all__ = [
    "ClarificationItem",
    "from_connection",
    "from_declared_input",
    "from_missing_param",
    "in_answer_order",
    "InteractionCard",
    "InteractionKind",
    "clarification",
    "execution",
    "plan_approval",
]
