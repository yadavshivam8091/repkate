"""Who owns `workflowId` and `version` on an authored document: code, never the model. The document's `workflowId` is a *logical slug* (`"gst_report_to_whatsapp"`) and is"""

from __future__ import annotations

import re
from typing import Any

from repkate_backend.modules.workflow_service.definition.schemas import WorkflowDocument

#: Seeded on create. Not incremented on edit — see the module docstring.
INITIAL_DOCUMENT_VERSION = "1.0"

_SLUG_MAX = 160


def apply_identity(
    document: dict[str, Any], base: WorkflowDocument | None, *, name_hint: str = "",
) -> dict[str, Any]:
    """Force `workflowId`/`version` onto a candidate document (mutates and returns it).

    Edit: copied verbatim from the base document. Create: slug from the document's
    own name (or ``name_hint``), version seeded.
    """
    if base is not None:
        document["workflowId"] = base.workflow_id
        document["version"] = base.version
        return document
    document["workflowId"] = slugify(document.get("name") or name_hint or "workflow")
    document["version"] = INITIAL_DOCUMENT_VERSION
    return document


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_")
    return (slug or "workflow")[:_SLUG_MAX]
