"""What a capability costs, read from the catalog.

Billing must not query another module's tables, so this adapter lives with the
table it reads and is handed to `billing_service` as a port at assembly time.

Resolution: usage rows carry the capability REF but not its version, so the
price is taken from the highest ENABLED version of that ref. A version bump is
therefore also a price change going forward, while past charges keep the price
they paid — `billing_usage.unit_credits` is the record, not this lookup.
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.core.logging import get_logger

from .models import CapabilityProviderAction

log = get_logger(__name__)


class CatalogCapabilityPrices:
    """Implements `billing_service.CapabilityPricePort`."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_capability_credits(self, capability_ref: str) -> Decimal | None:
        """Credits per execution, or ``None`` when the catalog has no row.

        ``None`` is not zero: it tells billing "the catalog does not know this
        ref", which is worth logging rather than silently charging nothing.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(CapabilityProviderAction.credits)
                .where(
                    CapabilityProviderAction.capability_ref == capability_ref,
                    CapabilityProviderAction.enabled.is_(True),
                )
                .order_by(CapabilityProviderAction.version.desc())
                .limit(1)
            )
            credits = result.scalar_one_or_none()

        if credits is None:
            log.warning("capability_price_unknown", capability_ref=capability_ref)
            return None
        return Decimal(credits)
