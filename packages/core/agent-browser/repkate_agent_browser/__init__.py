"""Reusable browser contracts and product kernel for Repkate.

Top-level entry point: ``run_recipe`` (the assembly facade the runtime's
``browser.scripted@v1`` capability calls). Everything else is importable from
the ``contracts`` / ``execution`` / ``authoring`` / ``healing`` subpackages.
"""

from .run import run_recipe

__all__ = ["run_recipe"]
