"""One store adapter for every connector, driven entirely by catalog metadata.

An action's `store` metadata says what role it plays and how the generic
contract maps onto its own inputs and outputs::

    {
      "role":     "list_rows | get_row | add_row | update_row",
      "location": ["spreadsheet_id", "sheet_id"],        # list_rows only: the inputs naming the store
      "params":   {"location.base_id": "base",            # generic name -> this action's input name
                   "row.key": "record_id",                #   (a location name defaults to itself)
                   "row.values": "fields",                #   values as one object
                   "rows.values": "values"},              #   values wrapped in a one-item list
      "fixed":    {"first_row_headers": true},            # constant inputs sent every call
      "rows":     "records",                              # list_rows: output path to the array
      "key":      "id",                                   # field holding the row key (row id / number)
      "key_stable": true,                                 # list_rows only: does that key survive rows
                                                          #   being added or removed? An identity the
                                                          #   store assigns does; a POSITION does not.
      "fields":   "fields"                                # field holding the column map; omit = the item itself
    }

A `find` action is the same idea for a store named rather than pinned::

    {
      "role": "find", "for": "spreadsheet_id",             # the location part it fills
      "name": "spreadsheet_name",                          # the key it is held under
      "thing": "sheet",                                    # the word a person would use
      "params": {"name": "spreadsheet_name"},              # its own input taking the name
      "id": "spreadsheets.0.id",                           # output path to the id
      "creates": true                                      # it would make one if missing
    }

Adding a connector is a seed, never code.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.core.logging import get_logger

from ..spec.contracts import StoreLocation
from .cache import RowsCache
from .ports import ConnectionIdPort, ConnectorCallPort, StoreCatalogPort, StoreRow, StoreUnavailable

log = get_logger(__name__)

_VERBS = {
    "list_rows": "list rows",
    "get_row": "read a row",
    "add_row": "add a row",
    "update_row": "update a row",
}


class CatalogStoreAdapter:
    def __init__(
        self,
        *,
        catalog: StoreCatalogPort,
        connections: ConnectionIdPort,
        connector: ConnectorCallPort,
        cache: RowsCache | None = None,
    ) -> None:
        self._catalog = catalog
        self._connections = connections
        self._connector = connector
        self._cache = cache or RowsCache()

    async def list_rows(
        self, location: StoreLocation, *, account_id: str, cursor: str | None, limit: int
    ) -> tuple[list[StoreRow], str | None]:
        rows = await self._all_rows(location, account_id)
        start = _offset(cursor)
        page = rows[start : start + limit]
        return page, str(start + limit) if start + limit < len(rows) else None

    async def get_row(
        self, location: StoreLocation, key: str, *, account_id: str
    ) -> StoreRow | None:
        action = await self._action(location.connector, "get_row", required=False)
        if action is None:
            # A plain sheet has no read-one action; the cached list answers instead.
            rows = await self._all_rows(location, account_id)
            return next((row for row in rows if row.key == key), None)
        output = await self._execute(action, location, account_id, {"row.key": key})
        return _row_of(output, action.store)

    async def add_row(
        self, location: StoreLocation, values: dict[str, Any], *, account_id: str,
        refresh: bool = True,
    ) -> str | None:
        action = await self._action(location.connector, "add_row")
        output = await self._execute(
            action, location, account_id, {"row.values": values, "rows.values": [values]}
        )
        if refresh:
            self._cache.invalidate(location)
        row = _row_of(output, action.store)
        return row.key or None if row else None

    async def update_row(
        self, location: StoreLocation, key: str, values: dict[str, Any], *, account_id: str,
        refresh: bool = True,
    ) -> StoreRow | None:
        action = await self._action(location.connector, "update_row")
        output = await self._execute(
            action, location, account_id, {"row.key": key, "row.values": values}
        )
        if refresh:
            self._cache.invalidate(location)
        return _row_of(output, action.store)

    async def key_stable(self, store: str) -> bool:
        """Does this store hand out a key that survives rows moving around?

        Catalog metadata answers, never code: a store whose `list_rows` is
        tagged `key_stable` gives every row a lasting identity, so a child row
        may hold that key. Anything else — including a store we know nothing
        about — is a position, and nothing may be linked on it.

        `store` is a connector id or the plain words a person used for it.
        """
        action = await self._action(_connector_key(store), "list_rows", required=False)
        return bool((getattr(action, "store", None) or {}).get("key_stable"))

    def forget(self, location: StoreLocation) -> None:
        """Drop this store's cached rows — one refresh after a press on many."""
        self._cache.invalidate(location)

    # ── internals ────────────────────────────────────────────────────────────

    async def _all_rows(self, location: StoreLocation, account_id: str) -> list[StoreRow]:
        cached = self._cache.get(location)
        if cached is not None:
            return cached
        action = await self._action(location.connector, "list_rows")
        output = await self._execute(action, location, account_id, {})
        rows = _rows_of(output, action.store)
        self._cache.set(location, rows)
        return rows

    async def _pinned(self, location: StoreLocation, account_id: str) -> dict[str, str]:
        """A named store becomes a pinned one: each finder turns the name the
        person gave into the id the store uses. Cached with the rows' TTL."""
        if not location.names:
            return location.params
        found = self._cache.resolved(account_id, location)
        if found is None:
            found = await self._find_ids(location, account_id)
            self._cache.remember(account_id, location, found)
        return found

    async def _find_ids(self, location: StoreLocation, account_id: str) -> dict[str, str]:
        lister = await self._action(location.connector, "list_rows")
        actions = await self._catalog.provider_actions(location.connector)
        params = dict(location.params)
        for part in lister.store.get("location") or []:
            if part in params:
                continue
            finder = _finder(actions, part, location.names)
            if finder is None:
                raise StoreUnavailable(f"{_display(actions, location.connector)} has no way to find it")
            name = location.names[finder.store["name"]]
            output = await self._execute(finder, location, account_id, {"name": name}, params=params)
            value = _dig(output, finder.store.get("id"))
            if value in (None, ""):
                thing = finder.store.get("thing") or "record"
                raise StoreUnavailable(f"Couldn't find a {thing} called '{name}'")
            params[part] = str(value)
        return params

    async def _action(self, connector: str, role: str, *, required: bool = True) -> Any | None:
        entries = await self._catalog.provider_actions(connector)
        for entry in entries:
            if (getattr(entry, "store", None) or {}).get("role") == role:
                return entry
        if not required:
            return None
        raise StoreUnavailable(f"{_display(entries, connector)} has no way to {_VERBS[role]}")

    async def _execute(
        self,
        action: Any,
        location: StoreLocation,
        account_id: str,
        semantic: dict[str, Any],
        *,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """`params` stands in for the location's own mid-resolution, when the
        finders are still turning names into ids."""
        where = params if params is not None else await self._pinned(location, account_id)
        meta = action.store
        params_map = meta.get("params") or {}
        payload: dict[str, Any] = dict(meta.get("fixed") or {})
        for name, value in where.items():
            payload[params_map.get(f"location.{name}", name)] = value
        for generic, value in semantic.items():
            if generic in params_map:
                payload[params_map[generic]] = _key_value(value) if generic == "row.key" else value
        display = action.display_name or location.connector
        connection_id = (await self._connections.connection_ids(account_id)).get(location.connector)
        if not connection_id:
            raise StoreUnavailable(f"{display} isn't connected")
        log.info(
            "store_call",
            connector=location.connector,
            role=meta.get("role"),
            capability_ref=action.capability_ref,
            location=where,
        )
        body = await self._connector.call(
            action.capability_ref,
            connection_id=connection_id,
            account_id=account_id,
            input=payload,
        )
        output = body.get("output") if isinstance(body, dict) and body.get("status") == "ok" else None
        if not isinstance(output, dict):
            raise StoreUnavailable(f"{display} didn't answer")
        return output


def _connector_key(store: str) -> str:
    """"Google Sheets" and "google_sheets" are the same store."""
    return "".join(ch if ch.isalnum() else "_" for ch in store.strip().lower()).strip("_")


def _display(entries: list[Any], connector: str) -> str:
    return next(
        (e.display_name for e in entries if getattr(e, "display_name", None)),
        connector.replace("_", " ").title(),
    )


def _finder(entries: list[Any], part: str, names: dict[str, str]) -> Any | None:
    """The action tagged to fill this part of the location from a name we hold;
    one that only looks is preferred over one that would create."""
    found = [
        e
        for e in entries
        if (meta := getattr(e, "store", None) or {}).get("role") == "find"
        and meta.get("for") == part
        and meta.get("name") in names
    ]
    return min(found, key=lambda e: bool(e.store.get("creates")), default=None)


def _dig(value: Any, path: str | None) -> Any:
    """Walk an output path; a numeric segment indexes a list."""
    for part in (path or "").split("."):
        if part.isdigit():
            value = value[int(part)] if isinstance(value, list) and len(value) > int(part) else None
        else:
            value = value.get(part) if isinstance(value, dict) and part else None
    return value


def _offset(cursor: str | None) -> int:
    return int(cursor) if cursor and cursor.isdigit() else 0


def _key_value(key: Any) -> Any:
    """Row numbers travel as numbers; everything else as given."""
    return int(key) if isinstance(key, str) and key.isdigit() else key


def _rows_of(output: dict[str, Any], meta: dict[str, Any]) -> list[StoreRow]:
    items = output
    for part in str(meta.get("rows") or "").split("."):
        items = items.get(part) if isinstance(items, dict) and part else items
    rows = [_row_of(item, meta) for item in items] if isinstance(items, list) else []
    return [row for row in rows if row is not None and row.key]


def _row_of(item: Any, meta: dict[str, Any]) -> StoreRow | None:
    if not isinstance(item, dict):
        return None
    key_name = meta.get("key")
    key = item.get(key_name) if key_name else None
    fields_name = meta.get("fields")
    fields = item.get(fields_name) if fields_name else {k: v for k, v in item.items() if k != key_name}
    return StoreRow(key="" if key is None else str(key), fields=fields if isinstance(fields, dict) else {})
