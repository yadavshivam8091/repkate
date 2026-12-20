"""Component 2 acceptance gates (rev 4 §10 gate 4): journal crash-tolerance."""

from __future__ import annotations

from pathlib import Path

import pytest
from repkate_agent_browser.contracts import JournalRecord
from repkate_agent_browser.execution.journal import (
    MAX_RECORD_BYTES,
    JournalCorruption,
    RecipeStepJournal,
)

DIGEST = "a" * 64


def _rec(step_id: str, sequence: int, status: str = "verified") -> JournalRecord:
    return JournalRecord(
        run_id="run_1", op_id="op_1", recipe_digest=DIGEST,
        step_id=step_id, attempt=1, sequence=sequence, status=status,  # type: ignore[arg-type]
        ts="2026-07-10T00:00:00Z",
    )


def _journal(tmp_path: Path) -> RecipeStepJournal:
    return RecipeStepJournal(tmp_path / "op_1.jsonl")


def test_append_and_replay_round_trip(tmp_path: Path) -> None:
    j = _journal(tmp_path)
    j.append(_rec("s1", 0), durable=False)
    j.append(_rec("s2", 1), durable=True)
    records = j.replay()
    assert [r.step_id for r in records] == ["s1", "s2"]
    assert all(r.verify() for r in records)


def test_truncated_final_line_is_tolerated(tmp_path: Path) -> None:
    j = _journal(tmp_path)
    j.append(_rec("s1", 0), durable=True)
    j.append(_rec("s2", 1), durable=True)
    path = tmp_path / "op_1.jsonl"
    raw = path.read_bytes()
    path.write_bytes(raw + b'{"run_id":"run_1","op_id":"op_1","step_i')  # crash mid-append
    records = j.replay()
    assert [r.step_id for r in records] == ["s1", "s2"]  # partial tail dropped


def test_checksum_corruption_midfile_raises(tmp_path: Path) -> None:
    j = _journal(tmp_path)
    j.append(_rec("s1", 0), durable=True)
    j.append(_rec("s2", 1), durable=True)
    path = tmp_path / "op_1.jsonl"
    lines = path.read_bytes().split(b"\n")
    lines[0] = lines[0].replace(b'"step_id":"s1"', b'"step_id":"HACKED"')  # breaks checksum
    path.write_bytes(b"\n".join(lines))
    with pytest.raises(JournalCorruption, match="checksum"):
        j.replay()


def test_non_monotonic_sequence_raises(tmp_path: Path) -> None:
    j = _journal(tmp_path)
    j.append(_rec("s1", 5), durable=True)
    j.append(_rec("s2", 2), durable=True)  # goes backwards
    with pytest.raises(JournalCorruption, match="monotonic"):
        j.replay()


def test_oversize_record_rejected(tmp_path: Path) -> None:
    j = _journal(tmp_path)
    huge = _rec("s1", 0).model_copy(update={"step_id": "x" * (MAX_RECORD_BYTES + 10)})
    with pytest.raises(ValueError, match="exceeds cap"):
        j.append(huge, durable=False)


def test_resume_point(tmp_path: Path) -> None:
    j = _journal(tmp_path)
    j.append(_rec("s1", 0, status="verified"), durable=True)
    j.append(_rec("s2", 1, status="started"), durable=True)
    records = j.replay()
    assert j.resume_step(records, ["s1", "s2", "s3"]) == "s2"
    assert j.resume_step([_rec("s1", 0), _rec("s2", 1)], ["s1", "s2"]) is None


def test_empty_journal_is_empty(tmp_path: Path) -> None:
    assert _journal(tmp_path).replay() == []
