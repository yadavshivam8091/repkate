"""Data transform executors shipped with capability declarations."""

from .duckdb.functions import DuckDbTransformConnector
from .jsonata.functions import JsonataTransformConnector

__all__ = ["DuckDbTransformConnector", "JsonataTransformConnector"]
