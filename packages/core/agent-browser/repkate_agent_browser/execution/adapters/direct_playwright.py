"""DirectPlaywrightAdapter — the V1 run-loop automation adapter (rev 4 §3).

Operates over an in-process Playwright page handle. No CDP, no LLM. All page
interaction funnels through ``_locator`` / small helper coroutines so a fake page
(tests) implements only a narrow surface. Selector ladders are walked in order;
the first rung that resolves (and is visible when required) wins.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import mimetypes
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from repkate_agent_browser.contracts import (
    Condition,
    ExtractOp,
    RecipeStep,
    SelectorObject,
)

from ..automation import (
    BrowserResourceLimitExceeded,
    DownloadedFile,
    ExtractResult,
    StepOutcome,
)


class SelectorResolutionError(RuntimeError):
    """No rung of a selector ladder resolved a usable element."""


class DirectPlaywrightAdapter:
    """Deterministic Playwright action surface for one run session."""

    def __init__(
        self,
        page: Any,
        *,
        download_dir: Path,
        max_download_bytes: int = 52_428_800,
    ) -> None:
        self._page = page
        self._download_dir = download_dir
        self._max_download_bytes = max_download_bytes
        self._downloads: set[Path] = set()
        self._secret_route_handler: Any | None = None

    async def current_url(self) -> str | None:
        return str(getattr(self._page, "url", "") or "") or None

    async def tab_count(self) -> int:
        context = getattr(self._page, "context", None)
        return len(getattr(context, "pages", ()) or ()) if context is not None else 1

    async def begin_secret_scope(self, allowed_origins: tuple[str, ...]) -> None:
        if self._secret_route_handler is not None:
            raise RuntimeError("secret request scope is already active")
        route_method = getattr(self._page, "route", None)
        if route_method is None:
            raise RuntimeError("browser provider cannot enforce secret-step egress")
        allowed = {_origin(value) for value in allowed_origins}
        allowed.discard(None)

        async def handler(route: Any) -> None:
            request = getattr(route, "request", None)
            request_url = str(getattr(request, "url", "") or "")
            if _origin(request_url) in allowed:
                await route.continue_()
            else:
                await route.abort("blockedbyclient")

        self._secret_route_handler = handler
        await route_method("**/*", handler)

    async def end_secret_scope(self) -> None:
        handler = self._secret_route_handler
        self._secret_route_handler = None
        if handler is None:
            return
        unroute = getattr(self._page, "unroute", None)
        if unroute is None:
            raise RuntimeError("browser provider cannot clear secret-step egress")
        await unroute("**/*", handler=handler)

    # ── step execution ─────────────────────────────────────────────────────────

    async def execute(self, step: RecipeStep, args: list[Any]) -> StepOutcome:
        method = step.method
        if method == "goto":
            await self._page.goto(str(args[0]), timeout=_first_timeout(step))
            return StepOutcome(ok=True, matched_rung=None)
        if method == "switch_tab":
            pages = list(getattr(getattr(self._page, "context", None), "pages", ()) or ())
            index = int(args[0])
            if index < 0 or index >= len(pages):
                raise IndexError(f"tab index {index} is out of range")
            self._page = pages[index]
            await self._page.bring_to_front()
            return StepOutcome(ok=True, matched_rung=None)
        if method == "handle_alert":
            action = str(args[0]).lower()
            if action not in {"accept", "dismiss"}:
                raise ValueError("handle_alert argument must be 'accept' or 'dismiss'")

            async def handle(dialog: Any) -> None:
                if action == "accept":
                    await dialog.accept()
                else:
                    await dialog.dismiss()

            self._page.once("dialog", handle)
            return StepOutcome(ok=True, matched_rung=None)
        if method == "press" and not step.selectors:
            await self._page.keyboard.press(str(args[0]))
            return StepOutcome(ok=True, matched_rung=None)

        rung, locator = await self._resolve_ladder(step.selectors)
        if method == "click":
            await locator.click(timeout=step.selectors[rung].timeout_ms)
        elif method == "fill":
            await locator.fill(str(args[0]), timeout=step.selectors[rung].timeout_ms)
        elif method == "select":
            await locator.select_option(str(args[0]))
        elif method == "press":
            await locator.press(str(args[0]))
        elif method == "upload":
            await locator.set_input_files(str(args[0]))
        elif method in {"wait_for", "assert", "extract"}:
            pass  # resolution + visibility already proved the condition
        else:  # pragma: no cover - guarded by recipe method enum
            raise ValueError(f"unsupported step method {method!r}")
        return StepOutcome(ok=True, matched_rung=rung)

    # ── conditions ───────────────────────────────────────────────────────────────

    async def assert_condition(self, cond: Condition) -> bool:
        if cond.kind == "url_matches":
            url = str(getattr(self._page, "url", "") or "")
            return fnmatch.fnmatch(url, cond.value or "")
        if cond.kind == "selector_visible":
            if cond.selector is None:
                return False
            try:
                _, locator = await self._resolve_ladder((cond.selector,))
            except SelectorResolutionError:
                return False
            return bool(await locator.is_visible())
        if cond.kind == "text_present":
            content = await self._page.locator("body").inner_text()
            return (cond.value or "") in content
        if cond.kind == "download_exists":
            return any(path.exists() for path in self._downloads)
        if cond.kind == "extract_evidence":
            return cond.op is not None  # evidence extraction proven by the executor
        return False  # pragma: no cover

    # ── extraction (deterministic only) ─────────────────────────────────────────

    async def extract(self, op: ExtractOp) -> ExtractResult:
        if op.extract == "read_json_script_tag":
            raw = await self._page.locator(f"script#{op.script_id}").text_content()
            if raw is None:
                raise ValueError(f"JSON script tag {op.script_id!r} was empty")
            return ExtractResult(into=op.into, value=json.loads(raw))
        if op.selector is None:
            raise ValueError(f"extract {op.extract!r} requires a selector")
        _, locator = await self._resolve_ladder((op.selector,))
        if op.extract == "text":
            return ExtractResult(into=op.into, value=(await locator.text_content()) or "")
        if op.extract == "attribute":
            value = await locator.get_attribute(op.attribute or "")
            return ExtractResult(into=op.into, value=value)
        if op.extract == "regex":
            text = (await locator.text_content()) or ""
            match = re.search(op.pattern or "", text)
            return ExtractResult(into=op.into, value=match.group(0) if match else None)
        if op.extract == "table":
            return ExtractResult(into=op.into, value=await _read_table(locator))
        raise ValueError(f"unsupported extract op {op.extract!r}")  # pragma: no cover

    # ── downloads (expect_download-wrapped) ──────────────────────────────────────

    async def download(self, step: RecipeStep, args: list[Any]) -> DownloadedFile:
        if step.trigger is None:
            raise ValueError("download step has no trigger")
        _, trigger = await self._resolve_ladder(step.trigger.selectors)
        self._download_dir.mkdir(parents=True, exist_ok=True)
        async with self._page.expect_download() as info:
            await trigger.click()
        download = await info.value
        filename = _safe_filename(await _download_name(download))
        target = _unique_target(self._download_dir, filename)
        await download.save_as(str(target))
        size = target.stat().st_size
        if size > self._max_download_bytes:
            target.unlink(missing_ok=True)
            raise BrowserResourceLimitExceeded(
                f"download {filename!r} is {size} bytes; limit is {self._max_download_bytes}"
            )
        digest = hashlib.sha256()
        with target.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        self._downloads.add(target)
        media_type, _ = mimetypes.guess_type(filename)
        return DownloadedFile(
            path=target,
            filename=target.name,
            size=size,
            sha256=digest.hexdigest(),
            media_type=media_type or "application/octet-stream",
        )

    # ── screenshots (policy-obeying) ─────────────────────────────────────────────

    async def screenshot(
        self, *, masks: list[SelectorObject], allowed: bool
    ) -> bytes | None:
        if not allowed:
            return None  # secret-entry state: no screenshot at all (rev 4 §3)
        mask_locators = [(await self._resolve_ladder((m,)))[1] for m in masks]
        result = await self._page.screenshot(mask=mask_locators)
        return bytes(result) if result is not None else None

    # ── locator resolution (the fakeable seam) ───────────────────────────────────

    async def _resolve_ladder(
        self, ladder: tuple[SelectorObject, ...]
    ) -> tuple[int, Any]:
        last_error: Exception | None = None
        for rung, selector in enumerate(ladder):
            try:
                locator = self._locator(selector)
                if selector.must_be_visible:
                    await locator.wait_for(state="visible", timeout=selector.timeout_ms)
                return rung, locator
            except Exception as exc:  # noqa: BLE001 - try the next rung
                if not _is_selector_miss(exc):
                    raise
                last_error = exc
        raise SelectorResolutionError(
            f"no selector rung resolved ({len(ladder)} tried)"
        ) from last_error

    def _locator(self, selector: SelectorObject) -> Any:
        page = self._page
        if selector.tab is not None:
            pages = list(getattr(getattr(self._page, "context", None), "pages", ()) or ())
            if selector.tab >= len(pages):
                raise IndexError(f"tab index {selector.tab} is out of range")
            page = pages[selector.tab]
        root = (
            page.frame_locator(selector.frame)
            if selector.frame is not None
            else page
        )
        if selector.strategy == "css":
            locator = root.locator(selector.value)
        elif selector.strategy == "xpath":
            locator = root.locator(f"xpath={selector.value}")
        elif selector.strategy == "text":
            locator = root.get_by_text(selector.value)
        elif selector.strategy == "role":
            locator = root.get_by_role(selector.value, name=selector.name)
        elif selector.strategy == "testid":
            locator = root.get_by_test_id(selector.value)
        else:  # pragma: no cover - guarded by SelectorStrategy enum
            raise ValueError(f"unknown selector strategy {selector.strategy!r}")
        if selector.index is not None:
            return locator.nth(selector.index)
        return locator if selector.strict else getattr(locator, "first", locator)


def _first_timeout(step: RecipeStep) -> int:
    return step.selectors[0].timeout_ms if step.selectors else 30000


async def _read_table(locator: Any) -> list[dict[str, str]]:
    rows = await locator.locator("tr").all()
    if not rows:
        return []
    headers = [
        (await cell.text_content()) or "" for cell in await rows[0].locator("th,td").all()
    ]
    out: list[dict[str, str]] = []
    for row in rows[1:]:
        cells = [(await c.text_content()) or "" for c in await row.locator("td").all()]
        out.append(dict(zip(headers, cells, strict=False)))
    return out


async def _download_name(download: Any) -> str:
    suggested = download.suggested_filename
    return suggested() if callable(suggested) else str(suggested)


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", name.strip()) or "download"
    return cleaned[:200]


def _unique_target(directory: Path, filename: str) -> Path:
    target = directory / filename
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    for index in range(1, 10_000):
        candidate = directory / f"{stem}_{index}{suffix}"
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"could not allocate a unique filename for {filename!r}")


def _origin(url: str) -> tuple[str, str, int] | None:
    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme == "wss":
        scheme = "https"
    if scheme != "https" or not parsed.hostname:
        return None
    return scheme, parsed.hostname.encode("idna").decode("ascii").lower(), parsed.port or 443


def _is_selector_miss(exc: Exception) -> bool:
    text = f"{type(exc).__name__}: {exc}".lower()
    fatal = ("target closed", "browser has been closed", "crashed", "disconnected")
    if any(marker in text for marker in fatal):
        return False
    return type(exc).__name__ == "TimeoutError" or any(
        marker in text
        for marker in ("strict mode violation", "not visible", "waiting for locator")
    )


__all__ = ["DirectPlaywrightAdapter", "SelectorResolutionError"]
