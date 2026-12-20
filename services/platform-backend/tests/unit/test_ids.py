from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest

from repkate_backend.common.ids import ID_MAX_LENGTH, new_id, new_runtime_id


def test_new_id_uses_compact_prefix_and_sortable_suffix() -> None:
    account_id = new_id("account")
    workflow_id = new_id("workflow")
    run_id = new_id("run")

    assert re.fullmatch(r"acct_[0-9A-HJKMNP-TV-Z]{26}", account_id)
    assert re.fullmatch(r"wf_[0-9A-HJKMNP-TV-Z]{26}", workflow_id)
    assert re.fullmatch(r"run_[0-9A-HJKMNP-TV-Z]{26}", run_id)
    assert len(account_id) <= ID_MAX_LENGTH
    assert len(workflow_id) <= ID_MAX_LENGTH
    assert len(run_id) <= ID_MAX_LENGTH


def test_notification_attempt_id_uses_compact_prefix() -> None:
    attempt_id = new_id("notification_attempt")

    assert re.fullmatch(r"nta_[0-9A-HJKMNP-TV-Z]{26}", attempt_id)
    assert len(attempt_id) <= ID_MAX_LENGTH


def test_account_runtime_id_uses_compact_time_based_shape() -> None:
    runtime_id = new_runtime_id(datetime(2026, 6, 16, 3, 48, 12, tzinfo=UTC))

    assert re.fullmatch(r"rt_20260616_034812_[0-9a-f]{4}", runtime_id)
    assert len(runtime_id) <= ID_MAX_LENGTH


def test_new_id_delegates_account_runtime_to_runtime_shape() -> None:
    runtime_id = new_id("account_runtime")

    assert re.fullmatch(r"rt_\d{8}_\d{6}_[0-9a-f]{4}", runtime_id)
    assert len(runtime_id) <= ID_MAX_LENGTH


def test_new_id_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="Unknown entity kind"):
        new_id("unknown")
