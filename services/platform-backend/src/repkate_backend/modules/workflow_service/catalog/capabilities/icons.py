"""Where a provider's brand icon comes from. Resolution order is deliberate:"""


from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

#: Provider names are ``^[a-z0-9][a-z0-9_-]*$`` (enforced on import). Anything
#: else never touches the filesystem: ``connector`` arrives straight from the URL
#: path, so "../.." must not be able to escape the icons directory.
_SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

_EXTENSIONS = (".png", ".svg", ".jpg", ".jpeg", ".webp")
_MEDIA_TYPES = {
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


@dataclass(frozen=True, slots=True)
class LocalIcon:
    path: Path
    media_type: str


class IconStore:
    """Read-only lookup over the self-hosted icon directory."""

    def __init__(self, directory: str | Path) -> None:
        self._root = Path(directory).resolve()

    def find(self, connector: str) -> LocalIcon | None:
        if not _SAFE_NAME.match(connector):
            return None
        for extension in _EXTENSIONS:
            candidate = (self._root / f"{connector}{extension}").resolve()
            # Belt and braces: the pattern already forbids separators, but a
            # containment check means a future pattern change cannot silently
            # turn into an arbitrary-file read.
            if not candidate.is_relative_to(self._root):
                continue
            if candidate.is_file():
                return LocalIcon(path=candidate, media_type=_MEDIA_TYPES[extension])
        return None

    def available(self) -> set[str]:
        """Every connector with a local icon — one directory scan, for the bulk
        endpoint rather than 754 stat calls."""
        if not self._root.is_dir():
            return set()
        return {
            entry.stem
            for entry in self._root.iterdir()
            if entry.is_file() and entry.suffix.lower() in _MEDIA_TYPES
        }
