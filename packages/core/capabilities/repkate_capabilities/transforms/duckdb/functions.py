"""Read-only DuckDB analysis capability for workspace artifacts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from repkate_contracts import CapabilityIntent, PermanentError

from ...base import action

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_BANNED_SQL_RE = re.compile(
    r"\b(copy|attach|detach|install|load|create|insert|update|delete|drop|alter|pragma)\b"
    r"|read_(csv|json|parquet|ndjson|text|blob)(?:_auto)?\s*\(",
    re.IGNORECASE,
)


class DuckDbTable(BaseModel):
    path: str = Field(min_length=1)
    format: str | None = None


class DuckDbQueryIn(BaseModel):
    query: str = Field(min_length=1)
    tables: dict[str, str | DuckDbTable] = Field(default_factory=dict)
    parameters: Any = None
    row_limit: int = Field(default=1000, ge=1, le=100_000)


class DuckDbQueryOut(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int
    columns: list[str] = Field(default_factory=list)


class DuckDbTransformConnector:
    category = "transform"
    name = "duckdb"
    connection = "none"
    runner = "native"

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Run a read-only SQL analysis over tabular files in the run workspace.",
            use_for=[
                "Analyze CSV, JSON, JSONL, or Parquet artifacts with SQL",
                "Filter, aggregate, join, and summarize tabular workflow data",
            ],
            not_for=["Modify files or databases", "Call an external API", "Ask a human"],
        ),
        tags=["transform", "duckdb", "sql", "analysis", "aggregate", "tabular"],
    )
    async def query(self, params: DuckDbQueryIn, ctx: Any) -> DuckDbQueryOut:
        query = _query(params.query)
        import duckdb

        connection = duckdb.connect(":memory:")
        try:
            _configure(connection)
            for name, spec in params.tables.items():
                _register_table(connection, ctx.workspace, name, spec)
            cursor = connection.execute(
                f"SELECT * FROM ({query}) AS __rk_duckdb_result LIMIT {params.row_limit}",
                params.parameters,
            )
            columns = [description[0] for description in cursor.description]
            rows = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
        except PermanentError:
            raise
        except Exception as exc:
            raise PermanentError(f"transform.duckdb.query failed: {exc}") from exc
        finally:
            connection.close()
        return DuckDbQueryOut(rows=rows, row_count=len(rows), columns=columns)


def _configure(connection: Any) -> None:
    connection.execute("SET autoinstall_known_extensions = false")
    connection.execute("SET autoload_known_extensions = false")


def _query(query: str) -> str:
    query = query.strip()
    if ";" in query:
        raise PermanentError("transform.duckdb.query must be a single SELECT statement")
    lowered = query.lower()
    if not (lowered.startswith("select ") or lowered.startswith("with ")):
        raise PermanentError("transform.duckdb.query must start with SELECT or WITH")
    if _BANNED_SQL_RE.search(query):
        raise PermanentError(
            "transform.duckdb.query may not access files directly or perform DDL/DML; "
            "declare workspace files through the tables parameter"
        )
    return query


def _register_table(
    connection: Any,
    workspace: Path,
    name: str,
    spec: str | DuckDbTable,
) -> None:
    if not _IDENTIFIER_RE.fullmatch(name):
        raise PermanentError(f"invalid DuckDB table name: {name!r}")
    table = DuckDbTable(path=spec) if isinstance(spec, str) else spec
    resolved = _resolve_workspace_path(workspace, table.path)
    reader = _reader_for(resolved, table.format)
    sql = (
        f"CREATE VIEW {_quote_identifier(name)} AS "
        f"SELECT * FROM {reader}({_quote_literal(str(resolved))})"
    )
    connection.execute(sql)


def _resolve_workspace_path(workspace: Path, path: str) -> Path:
    root = workspace.expanduser().resolve(strict=False)
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise PermanentError(f"transform.duckdb.query path escapes workspace: {path!r}") from exc
    if not resolved.exists() or not resolved.is_file():
        raise PermanentError(f"transform.duckdb.query table file does not exist: {path!r}")
    return resolved


def _reader_for(path: Path, fmt: str | None) -> str:
    suffix = (fmt or path.suffix.lstrip(".")).lower()
    if suffix in {"csv", "tsv"}:
        return "read_csv_auto"
    if suffix in {"json", "jsonl", "ndjson"}:
        return "read_json_auto"
    if suffix == "parquet":
        return "read_parquet"
    raise PermanentError(f"unsupported transform.duckdb.query table format: {suffix!r}")


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
