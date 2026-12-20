"""Billing service domain errors."""

from repkate_backend.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)


class UsageConflictError(ConflictError):
    code = "usage_fact_conflict"


class BillingValidationError(ValidationError):
    code = "billing_validation_error"


class NoCreditsError(ForbiddenError):
    """New work refused because the balance is at or under the account's floor.

    Work already in flight is never stopped by this — see `BillingService`.
    """

    code = "no_credits"


class NoSubscriptionError(NotFoundError):
    """Nothing to cancel or resume. Every account has a plan, so this means the
    free plan is not published — a deployment problem, not a customer one."""

    code = "no_subscription"
