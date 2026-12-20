"""Credit pricing — the pure half, where a bug is a money bug.

No database, no service: `pricing.py` is deliberately I/O-free so the arithmetic
that decides what a customer pays can be tested exhaustively and cheaply.
"""

from __future__ import annotations

from decimal import Decimal

from repkate_backend.modules.billing_service.constants import (
    REF_ASSISTANT_TURN,
    REF_BROWSER_STEP,
    REF_NOTIFICATION,
    SubjectType,
)
from repkate_backend.modules.billing_service.pricing import (
    capability_price,
    is_platform_ref,
    platform_price,
    split_debit,
)


def test_platform_ref_is_distinguishable_from_a_capability() -> None:
    """The single price key only works if the two namespaces cannot collide."""
    assert is_platform_ref(REF_BROWSER_STEP)
    assert not is_platform_ref("gmail:send_email")


def test_plan_overrides_the_code_default() -> None:
    price = platform_price(REF_BROWSER_STEP, SubjectType.workflow_run, {"browser_step": "12"})
    assert price == Decimal("12")


def test_plan_can_price_per_channel() -> None:
    prices = {"assistant_turn": {"slack": 1, "whatsapp": 4, "default": 2}}
    assert platform_price(REF_ASSISTANT_TURN, SubjectType.assistant_slack, prices) == Decimal(1)
    assert platform_price(REF_ASSISTANT_TURN, SubjectType.assistant_whatsapp, prices) == Decimal(4)
    # A channel the plan does not list falls to the plan's own default before
    # the code's.
    assert platform_price(REF_ASSISTANT_TURN, SubjectType.assistant_teams, prices) == Decimal(2)


def test_whatsapp_costs_more_than_slack_even_with_no_plan() -> None:
    """WhatsApp carries a real provider cost, so the subject overrides the
    generic platform price rather than relying on every plan to remember."""
    slack = platform_price(REF_ASSISTANT_TURN, SubjectType.assistant_slack, None)
    whatsapp = platform_price(REF_ASSISTANT_TURN, SubjectType.assistant_whatsapp, None)
    assert whatsapp > slack
    assert platform_price(REF_NOTIFICATION, SubjectType.notification_email, None) == Decimal(0)


def test_unknown_platform_key_is_zero_not_a_crash() -> None:
    assert platform_price("platform:nonsense", SubjectType.workflow_run, None) == Decimal(0)


def test_a_capability_with_no_price_is_free() -> None:
    """Webhooks and utilities are genuinely 0 — defaulting them to a charge
    would bill people for receiving a webhook."""
    assert capability_price(None) == Decimal(0)
    assert capability_price(Decimal("2.5")) == Decimal("2.5")


class TestSplitDebit:
    """Granted credits expire, so they must always be spent first."""

    def test_granted_covers_the_whole_charge(self) -> None:
        assert split_debit(Decimal(5), Decimal(10)) == (Decimal(5), Decimal(0))

    def test_charge_spills_into_purchased(self) -> None:
        assert split_debit(Decimal(12), Decimal(10)) == (Decimal(10), Decimal(2))

    def test_overdraft_lands_on_purchased(self) -> None:
        """With nothing granted, the whole charge — including the part that
        takes the account negative — sits in the bucket a top-up refills, so
        the debt clears itself."""
        assert split_debit(Decimal(8), Decimal(0)) == (Decimal(0), Decimal(8))

    def test_a_negative_granted_balance_is_not_spent_from(self) -> None:
        assert split_debit(Decimal(3), Decimal(-5)) == (Decimal(0), Decimal(3))

    def test_zero_charge_moves_nothing(self) -> None:
        assert split_debit(Decimal(0), Decimal(10)) == (Decimal(0), Decimal(0))


class TestSpendCategories:
    """The chart stacks by category, so the ref → category mapping is what
    decides whether "browser is eating my plan" is a true statement."""

    def test_platform_refs_map_to_their_own_categories(self) -> None:
        from repkate_backend.modules.billing_service.constants import (
            REF_RUN_ADMISSION,
            SpendCategory,
            category_for,
        )

        assert category_for(REF_BROWSER_STEP) == SpendCategory.browser
        assert category_for(REF_ASSISTANT_TURN) == SpendCategory.assistant
        assert category_for(REF_RUN_ADMISSION) == SpendCategory.run

    def test_anything_else_is_a_connector(self) -> None:
        from repkate_backend.modules.billing_service.constants import (
            SpendCategory,
            category_for,
        )

        assert category_for("gmail:send_email") == SpendCategory.connector
        assert category_for("some:new_thing") == SpendCategory.connector
