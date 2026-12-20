"""What a unit of work costs, in credits.

Pure functions, no I/O — pricing is the one place in this module where a bug is
a money bug, so it must be testable without a database.

Two sources of price, chosen by the ref:

  ``gmail:send_email``          → the catalog capability's own ``credits``
  ``platform:browser_step``     → the plan's ``platform_prices_json``, falling
                                  back to ``DEFAULT_PLATFORM_PRICES``

A missing platform price is NOT free: silently charging nothing for work that
costs us money is the failure mode worth engineering against.
"""

from __future__ import annotations

from decimal import Decimal

from .constants import (
    DEFAULT_PLATFORM_PRICES,
    PLATFORM_PREFIX,
    SUBJECT_PRICE_OVERRIDES,
    SubjectType,
)


def is_platform_ref(capability_ref: str) -> bool:
    return capability_ref.startswith(PLATFORM_PREFIX)


def platform_price(
    capability_ref: str,
    subject_type: SubjectType,
    plan_prices: dict[str, object] | None,
) -> Decimal:
    """Price for the platform's own work.

    Resolution order, most specific first:
      1. a subject override in the plan  (``assistant_turn.whatsapp``)
      2. a flat override in the plan     (``assistant_turn``)
      3. a subject override in code      (WhatsApp genuinely costs us money)
      4. the code default
    """
    key = capability_ref.removeprefix(PLATFORM_PREFIX)
    prices = plan_prices or {}
    raw = prices.get(key)

    if isinstance(raw, dict):
        # `{"slack": 1, "whatsapp": 2}` — keyed by the channel half of the subject.
        channel = subject_type.value.split("_", 1)[-1]
        if channel in raw:
            return _as_credits(raw[channel])
        if "default" in raw:
            return _as_credits(raw["default"])
    elif raw is not None:
        return _as_credits(raw)

    override = SUBJECT_PRICE_OVERRIDES.get((capability_ref, subject_type))
    if override is not None:
        return override

    return DEFAULT_PLATFORM_PRICES.get(capability_ref, Decimal("0"))


def capability_price(capability_credits: Decimal | None) -> Decimal:
    """Price for a catalog capability.

    ``None`` means the catalog has no opinion, which for a capability means
    free — platform/webhook/utility connectors are genuinely 0, and defaulting
    them to a charge would bill people for receiving a webhook.
    """
    return Decimal(capability_credits) if capability_credits is not None else Decimal("0")


def split_debit(
    amount: Decimal, balance_granted: Decimal
) -> tuple[Decimal, Decimal]:
    """Split a debit across the two buckets: granted first, then purchased.

    Granted credits expire, so spending them first is the only order that does
    not throw away credits the customer could have used. Whatever is left —
    including anything that takes the account negative — lands on ``purchased``,
    so the next top-up clears the debt with no special case.

    Returns ``(from_granted, from_purchased)``.
    """
    if amount <= 0:
        return Decimal("0"), Decimal("0")
    from_granted = min(amount, max(balance_granted, Decimal("0")))
    return from_granted, amount - from_granted


def _as_credits(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except (TypeError, ValueError, ArithmeticError):
        return Decimal("0")
