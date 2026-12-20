"""Dashboard aggregator — composes the analytics-home view-model. Reads workflows (this module's repo) + runs (the execution service, available on"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from repkate_backend.core.base import BaseService

from .repositories import WorkflowRepository
from .schemas.dashboard import (
    ActionItem,
    ActivityEvent,
    DashboardOut,
    DashboardStat,
    GeneratedReport,
    QuickAction,
    Throughput,
    ThroughputDay,
    TopWorkflow,
)
from .schemas.responses import workflow_badge


class _RunFeedPort(Protocol):
    async def list_account_runs(
        self, *, account_id: str, status: str | None, limit: int, cursor: str | None
    ) -> list[tuple[Any, str | None]]: ...


class _PendingPort(Protocol):
    """Work parked waiting on a human. Structural, so this module keeps its
    rule of never importing a sibling — the adapter lives in the interactions
    module and is resolved lazily (it registers AFTER this one)."""

    async def list_pending(self, account_id: str) -> list[dict[str, Any]]: ...


def _rel_time(ts: datetime | None, now: datetime) -> str:
    if ts is None:
        return ""
    mins = max(0, int((now - ts).total_seconds() // 60))
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins}m ago"
    hours = mins // 60
    if hours < 24:
        return f"{hours}h ago"
    return f"{hours // 24}d ago"


def _pct_trend(current: int, previous: int) -> str | None:
    """Percentage change, e.g. "+12% from last week".

    With no baseline it falls back to an absolute "+5 this week" rather than a
    percentage. "+100%" off a previous week of zero is arithmetically true and
    tells the reader nothing, but showing NOTHING on a new account reads as a
    broken card — the absolute count is honest and still informative.
    """
    if previous <= 0:
        return f"+{current} this week" if current > 0 else None
    delta = round((current - previous) / previous * 100)
    return f"{delta:+d}% from last week"


def _count_trend(current: int, previous: int) -> str | None:
    """Absolute change, for counts where a percentage would mislead — going
    from 1 failure to 2 is "+100%" but reads far worse than "+1"."""
    if current == previous:
        return None
    return f"{current - previous:+d} from last week"


def _point_trend(current: int | None, previous: int | None) -> str | None:
    """Percentage-POINT change, for a value that is itself a percentage."""
    if current is None or previous is None or current == previous:
        return None
    return f"{current - previous:+d} pts from last week"


_QUICK_ACTIONS = [
    QuickAction(id="qa_new", type="new_workflow", href="/"),
    QuickAction(id="qa_templates", type="browse_templates", href="/templates"),
    QuickAction(id="qa_runs", type="view_runs", href="/runs"),
]


class DashboardService(BaseService):
    def __init__(
        self,
        workflows: WorkflowRepository,
        runs: _RunFeedPort,
        pending: Callable[[], _PendingPort | None] | None = None,
    ) -> None:
        self._workflows = workflows
        self._runs = runs
        # A CALLABLE, not the port itself: the interactions module registers
        # after this one, so the object does not exist at construction time.
        self._pending = pending

    async def _list_pending(self, account_id: str) -> list[dict[str, Any]]:
        """Pending human-input items, or nothing if the port is unwired. A
        dashboard must still render when an optional module is absent."""
        provider = self._pending() if self._pending else None
        if provider is None:
            return []
        try:
            return await provider.list_pending(account_id)
        except Exception:  # pragma: no cover — never let this break the page
            return []

    async def compose(self, account_id: str) -> DashboardOut:
        now = datetime.now(UTC)
        workflows = await self._workflows.list_by_account(account_id, limit=200)
        run_pairs = await self._runs.list_account_runs(
            account_id=account_id, status=None, limit=200, cursor=None
        )

        badges = [
            workflow_badge(
                status=wf.status,
                active_version_id=wf.active_version_id,
                draft_version_id=wf.draft_version_id,
            )
            for wf in workflows
        ]
        live = sum(1 for b in badges if b in ("live", "live_editing"))
        drafts = sum(1 for b in badges if b == "draft")

        week_ago = now - timedelta(days=7)
        total_runs = len(run_pairs)
        completed = sum(1 for r, _ in run_pairs if r.status == "completed")
        failed = sum(1 for r, _ in run_pairs if r.status in ("failed", "cancelled"))
        terminal = completed + failed
        success_rate = round(completed / terminal * 100) if terminal else 0

        # Week-over-week deltas, all sharing one boundary.
        fortnight_ago = now - timedelta(days=14)
        this_week = [r for r, _ in run_pairs if r.created_at and r.created_at >= week_ago]
        last_week = [
            r
            for r, _ in run_pairs
            if r.created_at and fortnight_ago <= r.created_at < week_ago
        ]

        def _ok_rate(runs: list[Any]) -> int | None:
            done = [r for r in runs if r.status in ("completed", "failed", "cancelled")]
            if not done:
                return None
            return round(sum(1 for r in done if r.status == "completed") / len(done) * 100)

        # `live` and `drafts` are point-in-time counts, so there is no "last
        # week's value" to diff. What IS knowable is how many arrived this week,
        # from each workflow's own created_at — honest, and the same shape the
        # reference shows ("+3 from last week").
        new_live = sum(
            1
            for wf, badge in zip(workflows, badges, strict=True)
            if badge in ("live", "live_editing")
            and wf.created_at is not None
            and wf.created_at >= week_ago
        )
        new_drafts = sum(
            1
            for wf, badge in zip(workflows, badges, strict=True)
            if badge == "draft" and wf.created_at is not None and wf.created_at >= week_ago
        )

        stats = [
            DashboardStat(
                id="live",
                value=str(live),
                tone="brand",
                trend=f"+{new_live} this week" if new_live else None,
            ),
            DashboardStat(
                id="runs",
                value=str(total_runs),
                tone="neutral",
                trend=_pct_trend(len(this_week), len(last_week)),
            ),
            DashboardStat(
                id="drafts",
                value=str(drafts),
                tone="neutral",
                trend=f"+{new_drafts} this week" if new_drafts else None,
            ),
            DashboardStat(
                id="action", value=str(failed), tone="warning", urgent=failed > 0,
                href="/runs?status=failed",
                trend=_count_trend(
                    sum(1 for r in this_week if r.status in ("failed", "cancelled")),
                    sum(1 for r in last_week if r.status in ("failed", "cancelled")),
                ),
            ),
            DashboardStat(
                id="success",
                value=f"{success_rate}%",
                tone="success",
                trend=_point_trend(_ok_rate(this_week), _ok_rate(last_week)),
            ),
        ]

        # Approvals FIRST: something waiting on a person is more urgent than
        # something that already finished badly, and it is the only item here
        # the user can actually clear.
        action_items: list[ActionItem] = []
        for row in await self._list_pending(account_id):
            run_id = row.get("run_id")
            action_items.append(
                ActionItem(
                    id=f"ai_{row['id']}",
                    type="gate_awaiting",
                    title=str(row.get("prompt") or "Waiting for your approval"),
                    detail="Needs your response before this run can continue.",
                    actionable=bool(run_id),
                    href=f"/runs/{run_id}" if run_id else None,
                )
            )
        action_items += [
            ActionItem(
                id=f"ai_{run.id}",
                type="failed_deploy",
                title=f"{name or 'Workflow'} failed",
                detail=f"Run {run.id} ended in {run.status}.",
                href=f"/runs/{run.id}",
            )
            for run, name in run_pairs
            if run.status in ("failed", "cancelled")
        ]
        action_items = action_items[:8]

        activity = [
            ActivityEvent(
                id=f"ev_{run.id}",
                type="run_success" if run.status == "completed" else "run_failed"
                if run.status in ("failed", "cancelled") else "run_success",
                scope=["issues"] if run.status in ("failed", "cancelled") else [],
                time=_rel_time(run.created_at, now),
                detail=f"{name or 'Workflow'} — {run.status}",
            )
            for run, name in run_pairs[:8]
        ]

        recently_generated = [
            GeneratedReport(
                id=f"gen_{run.id}",
                name=f"{name or 'Workflow'} output",
                status="success" if run.status == "completed" else "failed",
                time=_rel_time(run.ended_at or run.created_at, now),
            )
            for run, name in run_pairs
            if run.status in ("completed", "failed")
        ][:5]

        # Top workflows by run count + success rate. `run_pairs` arrives newest
        # first, so the FIRST run seen for a workflow is its most recent — that
        # is where trigger and last-active come from.
        badge_by_id = {wf.id: badge for wf, badge in zip(workflows, badges, strict=True)}
        grouped: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "name": "Workflow",
                "runs": 0,
                "ok": 0,
                "terminal": 0,
                "trigger": None,
                "last_at": None,
            }
        )
        for run, name in run_pairs:
            g = grouped[run.workflow_id]
            g["name"] = name or "Workflow"
            g["runs"] += 1
            if g["last_at"] is None:
                g["last_at"] = run.ended_at or run.started_at or run.created_at
                g["trigger"] = getattr(run, "trigger_source", None) or None
            if run.status == "completed":
                g["ok"] += 1
                g["terminal"] += 1
            elif run.status in ("failed", "cancelled"):
                g["terminal"] += 1
        top_workflows = [
            TopWorkflow(
                id=wid,
                name=g["name"],
                runs=g["runs"],
                success_rate=round(g["ok"] / g["terminal"] * 100) if g["terminal"] else 0,
                trigger=g["trigger"],
                last_active=_rel_time(g["last_at"], now) or None,
                status=badge_by_id.get(wid),
            )
            for wid, g in sorted(grouped.items(), key=lambda kv: kv[1]["runs"], reverse=True)
        ][:5]

        # Throughput — runs per day over the last 7 days.
        by_day: dict[str, int] = defaultdict(int)
        for run, _ in run_pairs:
            if run.created_at is not None:
                by_day[run.created_at.date().isoformat()] += 1
        days = []
        for i in range(6, -1, -1):
            d = (now - timedelta(days=i)).date()
            days.append(ThroughputDay(label=d.strftime("%a"), value=by_day.get(d.isoformat(), 0)))
        throughput = Throughput(total=str(total_runs), days=days)

        return DashboardOut(
            stats=stats,
            action_items=action_items,
            system_health=[],  # sourced from the runtime fleet later
            activity=activity,
            recently_generated=recently_generated,
            throughput=throughput,
            top_workflows=top_workflows,
            quick_actions=list(_QUICK_ACTIONS),
        )
