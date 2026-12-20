"""Typed Notion action contracts."""

from pydantic import BaseModel, Field


class CreatePageIn(BaseModel):
    parent_page_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=2_000)
    title_property_name: str = Field(default="title", min_length=1, max_length=255)


class CreatePageOut(BaseModel):
    page_id: str
    url: str | None = None
