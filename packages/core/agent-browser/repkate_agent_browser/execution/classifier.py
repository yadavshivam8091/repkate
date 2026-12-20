"""Evidence-based browser failure classifier (rev 4 §8).

A failure is classified BEFORE any heal decision. Only a healthy page whose
target candidates changed becomes SELECTOR_DRIFT (the sole heal trigger). A
timeout alone is transient, not drift; a login redirect is session-expired, not
drift. Declared portal markers (classes 3-8) win over the drift default.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from repkate_agent_browser.contracts import BrowserFailureClass, Condition, PortalMarkers

from .adapters.direct_playwright import SelectorResolutionError

ConditionCheck = Callable[[Condition], Awaitable[bool]]

_CRASH_HINTS = ("target closed", "target crashed", "browser has been closed", "disconnected")
_NET_HINTS = ("timeout", "net::", "err_", "econnreset", "dns")


class BrowserFailureClassifier:
    """Classifies a step failure using the exception plus declared portal markers."""

    def __init__(self, markers: PortalMarkers) -> None:
        self._markers = markers

    async def classify(
        self, error: BaseException, *, check: ConditionCheck
    ) -> BrowserFailureClass:
        text = f"{type(error).__name__}: {error}".lower()

        if _matches(text, _CRASH_HINTS):
            return BrowserFailureClass.BROWSER_CRASHED
        if type(error).__name__ == "TimeoutError" or _matches(text, _NET_HINTS):
            # a bare timeout may still be a marker page (login/captcha) — check those first
            marker = await self._first_marker(check)
            return marker or BrowserFailureClass.NET_TRANSIENT

        marker = await self._first_marker(check)
        if marker is not None:
            return marker
        if isinstance(error, SelectorResolutionError):
            return BrowserFailureClass.SELECTOR_DRIFT
        return BrowserFailureClass.UNKNOWN

    async def _first_marker(self, check: ConditionCheck) -> BrowserFailureClass | None:
        # precedence order per §8 (session → bot → geo → access → captcha → business)
        for conditions, klass in (
            (self._markers.session_expired, BrowserFailureClass.SESSION_EXPIRED),
            (self._markers.bot_wall, BrowserFailureClass.BOT_WALL),
            (self._markers.geo_blocked, BrowserFailureClass.GEO_BLOCKED),
            (self._markers.access_denied, BrowserFailureClass.ACCESS_DENIED),
            (self._markers.captcha_required, BrowserFailureClass.CAPTCHA_REQUIRED),
            (self._markers.business_validation, BrowserFailureClass.BUSINESS_VALIDATION),
        ):
            for condition in conditions:
                if await check(condition):
                    return klass
        return None


def _matches(text: str, hints: tuple[str, ...]) -> bool:
    return any(hint in text for hint in hints)


__all__ = ["BrowserFailureClassifier"]
