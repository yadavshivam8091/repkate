"""Version constants shared by backend (compose-time) and runtime (run-time).

These are the tripwires: the runtime stamps them into ``capabilities.json``;
the backend sync endpoint REJECTS a payload whose ``map_version`` differs from
the one this package supports. Both sides pin the SAME tag of this package, so
a mismatch can only mean a skewed deployment — fail loudly, never coerce.
"""

from __future__ import annotations

#: Mapping grammar version (D2): structured $ref / $template / $coalesce.
MAP_VERSION = "map.v1"

#: Envelope schema for the capability catalog sync payload.
SYNC_SCHEMA = "capabilities.sync.v1"

#: Authoring document schema (camelCase, routes on condition nodes).
WORKFLOW_SCHEMA = "workflow.v1"

#: Execution document schema (snake_case, flat linear ops with per-op when).
RUN_PLAN_SCHEMA = "run_plan.v1"
