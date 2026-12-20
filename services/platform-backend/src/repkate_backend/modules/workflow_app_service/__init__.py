"""Product App — user-composed containers over N workflows.

An app is not a projection of one workflow: it is a named product surface
holding sections (business capabilities), their backing workflows, the one
transformer per section that turns run facts into rows, and the app's own copy
of those facts. Composition and run facts live here; run internals never do.
"""

from .constants import AppStatus, RowState, SectionArchetype, SourceKind, SpecSource
from .models import (
    ProductApp,
    ProductAppRun,
    ProductAppSection,
    ProductAppSource,
    ProductAppTransformer,
)
from .module import WorkflowAppServiceModule
from .repository import WorkflowAppRepository
from .service import WorkflowAppService

__all__ = [
    "AppStatus",
    "ProductApp",
    "ProductAppRun",
    "ProductAppSection",
    "ProductAppSource",
    "ProductAppTransformer",
    "RowState",
    "SectionArchetype",
    "SourceKind",
    "SpecSource",
    "WorkflowAppRepository",
    "WorkflowAppService",
    "WorkflowAppServiceModule",
]
