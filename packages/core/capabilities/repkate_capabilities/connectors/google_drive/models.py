"""Typed Google Drive action contracts."""

from pydantic import BaseModel, Field


class CreateFolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    parent_folder_id: str | None = Field(default=None, min_length=1)


class CreateFolderOut(BaseModel):
    folder_id: str
    name: str
    web_view_link: str | None = None
