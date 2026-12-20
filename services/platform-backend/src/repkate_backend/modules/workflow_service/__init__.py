"""Workflow domain: the author → deploy → run → observe lifecycle as one service. Sub-packages: definition (workflow CRUD + authz enforcement), catalog (capability"""

from .module import WorkflowServiceModule

__all__ = ["WorkflowServiceModule"]
