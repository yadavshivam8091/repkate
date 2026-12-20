"""Build `cases.jsonl` from the raw research rows + the hand-authored labels.

The rows live outside this repo (they are research notes, not application code):

    <rows-dir>/_rows_01.py ... _rows_10.py

Each `ROWS` entry is a 13-tuple:

    0 Category, 1 Who, 2 Name, 3 What it does, 4 Manual today, 5 Pain, 6 Level,
    7 Region, 8 Trigger, 9 Value, 10 Existing products,
    11 Steps/integrations/custom, 12 App candidate

Ids are assigned by position (`r001`..`r123`) across the files in numeric order,
so they are stable as long as nobody reorders the source. `labels.py` is keyed on
those ids and carries the two things a machine cannot derive: the one-line request
and the label.

Run:
    uv run python -m evals.classifier.dataset
    ROWS_DIR=/some/other/path uv run python -m evals.classifier.dataset
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

from .labels import LABELS

DEFAULT_ROWS_DIR = Path(os.environ.get("CLASSIFIER_ROWS_DIR", "evals/classifier/rows"))
OUT_PATH = Path(__file__).with_name("cases.jsonl")


def _load_rows(rows_dir: Path) -> list[tuple[Any, ...]]:
    """Every ROWS tuple from _rows_01.py .. _rows_10.py, in file order."""
    rows: list[tuple[Any, ...]] = []
    for path in sorted(rows_dir.glob("_rows_*.py")):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        if spec is None or spec.loader is None:  # pragma: no cover - unreachable
            raise RuntimeError(f"cannot import {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        rows.extend(module.ROWS)
    return rows


def build(rows_dir: Path = DEFAULT_ROWS_DIR) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for index, row in enumerate(_load_rows(rows_dir), start=1):
        if len(row) != 13:
            raise ValueError(f"row {index} has {len(row)} fields, expected 13")
        case_id = f"r{index:03d}"
        request, label, reason, confidence = LABELS[case_id]
        cases.append(
            {
                "id": case_id,
                "category": row[0],
                "name": row[2],
                # The ONLY field the classifier sees.
                "request": request,
                # Labelling evidence. Never shown to the classifier.
                "evidence": f"{row[3]}\n\n{row[11]}",
                "label": label,
                "label_reason": reason,
                "label_confidence": confidence,
            }
        )
    return cases


def main() -> int:
    rows_dir = Path(os.environ.get("ROWS_DIR", DEFAULT_ROWS_DIR))
    if not rows_dir.is_dir():
        print(f"rows dir not found: {rows_dir} (set ROWS_DIR)", file=sys.stderr)
        return 1

    cases = build(rows_dir)
    missing = set(LABELS) - {c["id"] for c in cases}
    if missing:
        raise ValueError(f"labels with no matching row: {sorted(missing)}")

    with OUT_PATH.open("w", encoding="utf-8") as handle:
        for case in cases:
            handle.write(json.dumps(case, ensure_ascii=False) + "\n")

    agents = sum(1 for c in cases if c["label"] == "agent_workflow")
    low = sum(1 for c in cases if c["label_confidence"] == "low")
    print(f"wrote {len(cases)} cases -> {OUT_PATH}")
    print(f"  labels: {len(cases) - agents} workflow / {agents} agent_workflow")
    print(f"  confidence: {len(cases) - low} high / {low} low")
    return 0


def demo() -> None:
    """Self-check: the extractor and the label table agree on shape."""
    cases = build()
    assert len(cases) == 123, len(cases)
    assert len(cases) == len(LABELS), "row count and label count disagree"
    assert {c["id"] for c in cases} == set(LABELS), "id mismatch"
    for case in cases:
        assert case["label"] in {"workflow", "agent_workflow"}, case["id"]
        assert case["label_confidence"] in {"high", "low"}, case["id"]
        assert case["request"] and case["evidence"], case["id"]
        # The impoverishment is the point: the request must not be the evidence.
        assert case["request"] not in case["evidence"], case["id"]
    print(f"ok: {len(cases)} cases")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        raise SystemExit(main())
