"""Typed Microsoft Excel 365 action contracts."""

from pydantic import BaseModel, Field


class AddTableRowIn(BaseModel):
    drive_item_id: str = Field(min_length=1)
    table_name: str = Field(min_length=1)
    values: list[str | int | float | bool | None] = Field(min_length=1)


class AddTableRowOut(BaseModel):
    row_index: int | None = None
    row_id: str | None = None
