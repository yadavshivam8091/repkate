"""Typed Google Sheets action contracts."""

from pydantic import BaseModel, Field


class AppendValuesIn(BaseModel):
    spreadsheet_id: str = Field(min_length=1)
    range: str = Field(min_length=1)
    values: list[list[str | int | float | bool | None]] = Field(min_length=1)
    value_input_option: str = Field(default="USER_ENTERED", pattern="^(RAW|USER_ENTERED)$")


class AppendValuesOut(BaseModel):
    spreadsheet_id: str
    updated_range: str | None = None
    updated_rows: int = 0
