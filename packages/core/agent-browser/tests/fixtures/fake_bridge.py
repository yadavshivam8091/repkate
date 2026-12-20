"""Fake stdio NDJSON bridge process used by test_stagehand_bridge.py.

Mimics browser-bridge/bridge.mjs's protocol exactly (same event types/shape)
without needing real Node or the npm Stagehand package in CI. Behavior is
driven entirely by the incoming request so tests can exercise success,
failure, and slow-response paths from one fixture.
"""

from __future__ import annotations

import json
import sys


def _emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def main() -> None:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        request = json.loads(line)
        request_id = request.get("request_id")

        if request.get("type") == "browser.end":
            _emit({"request_id": request_id, "type": "browser.ended"})
            return

        if request.get("type") != "browser.execute":
            continue

        goal = request["task"]["goal"]
        _emit(
            {
                "request_id": request_id,
                "type": "browser.started",
                "cdp_url": request["runtime"]["cdp_url"],
            }
        )

        if goal == "trigger slow response":
            # Intentionally never respond further -- caller times out.
            continue

        if goal == "trigger malformed output":
            # Simulates a corrupted/partial write on the bridge's stdout —
            # the adapter must treat this as a broken pipe (kill + fresh
            # process next time), not crash with an unhandled JSONDecodeError.
            sys.stdout.write("{not valid json\n")
            sys.stdout.flush()
            continue

        if goal == "trigger failure":
            _emit(
                {
                    "request_id": request_id,
                    "type": "browser.failed",
                    "error": "simulated bridge failure",
                }
            )
            continue

        if goal == "echo request":
            # Lets the Python-side test assert on exactly what the adapter
            # actually sent over the wire (cache_dir key, variables,
            # output_schema) without needing a real Node bridge.
            _emit(
                {
                    "request_id": request_id,
                    "type": "browser.completed",
                    "result": {
                        "success": True,
                        "message": "echo",
                        "actions": [
                            {
                                "type": "extract",
                                "result": {
                                    "cache_dir": request["runtime"]["cache_dir"],
                                    "variables": request["task"].get("variables"),
                                    "output_schema": request["task"].get("output_schema"),
                                },
                            }
                        ],
                        "usage": {"input_tokens": 1, "output_tokens": 1},
                    },
                }
            )
            continue

        if goal == "read the heading":
            _emit(
                {
                    "request_id": request_id,
                    "type": "browser.completed",
                    "result": {
                        "success": True,
                        "message": "Extracted the heading successfully.",
                        "actions": [
                            {
                                "type": "ariaTree",
                                "pageUrl": "https://example.test/page",
                            },
                            {
                                "type": "extract",
                                "instruction": "extract the heading",
                                "result": {"heading": "Example Domain"},
                                "pageUrl": "https://example.test/page",
                            },
                            {"type": "done", "reasoning": "Task completed."},
                        ],
                        "usage": {
                            "input_tokens": 1200,
                            "output_tokens": 40,
                        },
                    },
                }
            )
            continue

        # Default: plain success, no extract action -- message-only outputs.
        _emit(
            {
                "request_id": request_id,
                "type": "browser.completed",
                "result": {
                    "success": True,
                    "message": f"Completed goal: {goal}",
                    "actions": [{"type": "done", "reasoning": "Task completed."}],
                    "usage": {"input_tokens": 500, "output_tokens": 20},
                },
            }
        )


if __name__ == "__main__":
    main()
