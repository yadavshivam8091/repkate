#!/usr/bin/env python3
"""Golden smoke tests for the translated notion connector.

Run from repkate-core/capabilities:
    uv run python ../tools/piece-importer/test_generated_notion.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

GENERATED = Path(__file__).parent / "generated" / "notion"
PKG = "repkate_capabilities.connectors.notion"


def _load() -> object:
    import repkate_capabilities.connectors  # noqa: F401

    spec = importlib.util.spec_from_file_location(
        PKG, GENERATED / "__init__.py", submodule_search_locations=[str(GENERATED)]
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[PKG] = module
    spec.loader.exec_module(module)
    return module


class FakeHttp:
    def __init__(self, body: dict) -> None:
        self.body = body
        self.requests: list = []

    async def request(self, provider, request, *, run_id):
        self.requests.append((provider, request))
        return SimpleNamespace(status=200, body=self.body)


def ctx_with(body: dict):
    http = FakeHttp(body)
    return SimpleNamespace(run_id="run_notion_1", connector_http=http), http


async def main() -> None:
    module = _load()
    connector = module.NotionConnector()
    models = sys.modules[f"{PKG}.models"]

    # ── create_page: parent + title + paragraphs + version header ───────────
    ctx, http = ctx_with({"id": "pg_1", "url": "https://notion.so/pg_1"})
    out = await connector.create_page(
        models.CreatePageIn(page_id="parent_1", title="Filing summary",
                            content="Line one.\n\nLine two."),
        ctx,
    )
    provider, req = http.requests[0]
    assert provider == "notion" and req.method == "POST" and req.path == "/v1/pages"
    assert req.headers["Notion-Version"] == "2022-06-28"
    assert req.side_effecting is True
    assert req.json_body["parent"] == {"page_id": "parent_1"}
    title_rich = req.json_body["properties"]["title"]["title"]
    assert title_rich[0]["text"]["content"] == "Filing summary"
    assert len(req.json_body["children"]) == 2  # blank line split
    assert out.page_id == "pg_1" and out.url == "https://notion.so/pg_1"
    print("PASS create_page")

    # ── find_page: search body + exact-match client filter ──────────────────
    ctx, http = ctx_with({"results": [
        {"id": "p1", "url": "u1",
         "properties": {"Name": {"type": "title",
                                 "title": [{"plain_text": "GST June"}]}}},
        {"id": "p2", "url": "u2",
         "properties": {"Name": {"type": "title",
                                 "title": [{"plain_text": "GST June draft"}]}}},
    ]})
    out = await connector.find_page(
        models.FindPageIn(title="GST June", exact_match=True, limit=5), ctx
    )
    _, req = http.requests[0]
    assert req.path == "/v1/search"
    assert req.json_body["filter"] == {"property": "object", "value": "page"}
    assert req.json_body["page_size"] == 5
    assert [p.id for p in out.pages] == ["p1"]  # exact match filtered client-side
    print("PASS find_page")

    # ── create_database_item: parent database + properties passthrough ──────
    ctx, http = ctx_with({"id": "row_1", "url": "https://notion.so/row_1"})
    props = {"Name": {"title": [{"text": {"content": "Sharma Traders"}}]},
             "Status": {"select": {"name": "Filed"}}}
    out = await connector.create_database_item(
        models.CreateDatabaseItemIn(database_id="db_1", properties=props), ctx
    )
    _, req = http.requests[0]
    assert req.path == "/v1/pages"
    assert req.json_body["parent"] == {"database_id": "db_1"}
    assert req.json_body["properties"] == props
    assert "children" not in req.json_body
    assert out.page_id == "row_1"
    print("PASS create_database_item")

    # ── archive / restore share the PATCH pages endpoint ─────────────────────
    ctx, http = ctx_with({"id": "row_1", "archived": True})
    out = await connector.archive_database_item(
        models.ArchiveDatabaseItemIn(database_item_id="row 1"), ctx
    )
    _, req = http.requests[0]
    assert req.method == "PATCH" and req.path == "/v1/pages/row%201"  # URL-encoded
    assert req.json_body == {"archived": True}
    assert out.archived is True
    print("PASS archive_database_item")

    # ── list_database_pages: query endpoint + cursor + filter ────────────────
    ctx, http = ctx_with({"results": [
        {"id": "r1", "url": "u", "properties": {"Status": {"type": "select"}}}],
        "next_cursor": "cur_2"})
    out = await connector.list_database_pages(
        models.ListDatabasePagesIn(database_id="db 9", limit=25, cursor="cur_1",
                                   filter={"property": "Status",
                                           "select": {"equals": "Filed"}}),
        ctx,
    )
    _, req = http.requests[0]
    assert req.path == "/v1/databases/db%209/query"
    assert req.json_body["page_size"] == 25
    assert req.json_body["start_cursor"] == "cur_1"
    assert req.json_body["filter"]["select"] == {"equals": "Filed"}
    assert out.next_cursor == "cur_2" and out.pages[0].id == "r1"
    print("PASS list_database_pages")

    # ── add_comment ──────────────────────────────────────────────────────────
    ctx, http = ctx_with({"id": "cm_1", "discussion_id": "disc_1"})
    out = await connector.add_comment(
        models.AddCommentIn(page_id="pg_1", comment_text="Approved by CA"), ctx
    )
    _, req = http.requests[0]
    assert req.path == "/v1/comments" and req.side_effecting is True
    assert req.json_body["rich_text"][0]["text"]["content"] == "Approved by CA"
    assert out.comment_id == "cm_1" and out.discussion_id == "disc_1"
    print("PASS add_comment")

    # ── get_page_or_block_children: text extraction ──────────────────────────
    ctx, http = ctx_with({"results": [
        {"id": "b1", "type": "paragraph", "has_children": False,
         "paragraph": {"rich_text": [{"plain_text": "Hello "},
                                     {"plain_text": "world"}]}}]})
    out = await connector.get_page_or_block_children(
        models.GetPageOrBlockChildrenIn(parent_id="pg_1"), ctx
    )
    assert out.blocks[0].text == "Hello world"
    print("PASS get_page_or_block_children")

    # ── fail-closed + scanner metadata ───────────────────────────────────────
    ctx = SimpleNamespace(run_id="r", connector_http=None)
    try:
        await connector.create_page(
            models.CreatePageIn(page_id="x", title="t"), ctx
        )
        raise AssertionError("expected fail-closed RuntimeError")
    except RuntimeError:
        print("PASS fail-closed without connector_http")

    writes = ["create_page", "append_to_page", "archive_database_item",
              "restore_database_item", "add_comment", "create_database_item",
              "update_database_item"]
    reads = ["find_page", "get_page_or_block_children", "get_page_comments",
             "list_databases", "list_database_pages", "notion_find_database_item",
             "retrieve_database"]
    for name in writes + reads:
        fn = getattr(type(connector), name)
        assert getattr(fn, "__rk_capability__", False), name
        assert fn.__rk_side_effecting__ is (name in writes), name
    print(f"PASS @capability metadata on all {len(writes) + len(reads)} actions "
          f"({len(writes)} write, {len(reads)} read)")


if __name__ == "__main__":
    asyncio.run(main())
