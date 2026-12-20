"""Crash-tolerant recipe step-journal implementation (rev 4 §5).

Append-only JSONL, single writer (enforced by the run execution lease — NOT
here; see §5). One canonical record per line, monotonic sequence, per-line
checksum, bounded record size, fsync on side-effecting transitions. The reader
tolerates exactly ONE truncated final line (a crash mid-append); any other
corruption stops recovery loudly.
"""

import json
import os
import re
from pathlib import Path
from typing import Any

from ..contracts.journal import JournalRecord

MAX_RECORD_BYTES = 16384
_SNAPSHOT_REF = re.compile(r"^[0-9a-f]{64}\.json$")


class JournalCorruption(RuntimeError):
    """The journal is damaged beyond the single-truncated-tail allowance."""


class RecipeStepJournal:
    """One journal file for one (run, op). Assumes a single writer (lease-enforced)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, record: JournalRecord, *, durable: bool) -> None:
        """Append one sealed record. ``durable`` fsyncs (side-effecting transitions)."""
        sealed = record.sealed()
        line = json.dumps(sealed.model_dump(mode="json"), separators=(",", ":")) + "\n"
        raw = line.encode("utf-8")
        if len(raw) > MAX_RECORD_BYTES:
            raise ValueError(f"journal record {len(raw)}B exceeds cap {MAX_RECORD_BYTES}B")
        fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, raw)
            if durable:
                os.fsync(fd)
        finally:
            os.close(fd)

    def replay(self) -> list[JournalRecord]:
        """Read all records; tolerate one truncated final line, verify checksums+sequence."""
        if not self._path.exists():
            return []
        lines = self._path.read_bytes().split(b"\n")
        # a well-formed file ends with "\n" → last element is empty; drop it
        if lines and lines[-1] == b"":
            lines.pop()
        records: list[JournalRecord] = []
        for index, raw in enumerate(lines):
            is_last = index == len(lines) - 1
            try:
                record = JournalRecord.model_validate_json(raw)
            except ValueError as exc:
                if is_last:
                    break  # crash mid-append on the final line — allowed
                raise JournalCorruption(f"journal line {index} is not a valid record") from exc
            if not record.verify():
                if is_last:
                    break
                raise JournalCorruption(f"journal line {index} failed checksum")
            records.append(record)
        _check_monotonic(records)
        return records

    def save_result(self, payload: dict[str, Any]) -> str:
        """Persist one immutable result snapshot and return its journal-safe reference."""
        import hashlib

        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ref = f"{hashlib.sha256(raw).hexdigest()}.json"
        directory = self._snapshot_dir
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / ref
        if target.exists():
            return ref
        temporary = directory / f".{ref}.{os.getpid()}.tmp"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            _write_all(fd, raw)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temporary, target)
        return ref

    def load_result(self, ref: str) -> dict[str, Any]:
        """Load and verify a result snapshot referenced by a journal record."""
        import hashlib

        if not _SNAPSHOT_REF.fullmatch(ref):
            raise JournalCorruption(f"invalid result snapshot reference {ref!r}")
        path = self._snapshot_dir / ref
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise JournalCorruption(f"missing result snapshot {ref!r}") from exc
        if hashlib.sha256(raw).hexdigest() != ref.removesuffix(".json"):
            raise JournalCorruption(f"result snapshot {ref!r} failed checksum")
        try:
            value = json.loads(raw)
        except ValueError as exc:
            raise JournalCorruption(f"result snapshot {ref!r} is invalid JSON") from exc
        if not isinstance(value, dict):
            raise JournalCorruption(f"result snapshot {ref!r} is not an object")
        return value

    @property
    def _snapshot_dir(self) -> Path:
        return self._path.parent / f"{self._path.name}.results"

    def resume_step(self, records: list[JournalRecord], step_ids: list[str]) -> str | None:
        """First step id not yet ``verified``; None = every step is verified (done)."""
        verified = {r.step_id for r in records if r.status in {"verified", "skipped"}}
        for step_id in step_ids:
            if step_id not in verified:
                return step_id
        return None


def _check_monotonic(records: list[JournalRecord]) -> None:
    last = -1
    for record in records:
        if record.sequence <= last:
            raise JournalCorruption(
                f"non-monotonic sequence {record.sequence} after {last}"
            )
        last = record.sequence


def _write_all(fd: int, raw: bytes) -> None:
    offset = 0
    while offset < len(raw):
        written = os.write(fd, raw[offset:])
        if written <= 0:
            raise OSError("short journal snapshot write")
        offset += written


__all__ = ["JournalCorruption", "MAX_RECORD_BYTES", "RecipeStepJournal"]
