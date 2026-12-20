"""Typed Zoho CRM action contracts."""

from pydantic import BaseModel, Field


class CreateLeadIn(BaseModel):
    last_name: str = Field(min_length=1, max_length=255)
    company: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=32)
    additional_fields: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class CreateLeadOut(BaseModel):
    lead_id: str
    status: str
    message: str | None = None
