"""Durable JSONL journal for browser execution-strategy transitions."""

from __future__ import annotations

import os
from pathlib import Path

from repkate_agent_browser.contracts import BrowserStrategyTransition


class BrowserTransitionJournal:
    def __init__(self, path: Path) -> None:
        self._path = path

    async def append(self, transition: BrowserStrategyTransition) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as stream:
            stream.write(transition.model_dump_json() + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def replay(self) -> list[BrowserStrategyTransition]:
        if not self._path.exists():
            return []
        return [
            BrowserStrategyTransition.model_validate_json(line)
            for line in self._path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]


__all__ = ["BrowserTransitionJournal"]
