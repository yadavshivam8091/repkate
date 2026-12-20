"""Typed HubSpot CRM action contracts."""

from pydantic import BaseModel, Field


class CreateContactIn(BaseModel):
    email: str | None = Field(default=None, max_length=320)
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    additional_properties: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class CreateContactOut(BaseModel):
    contact_id: str
    created_at: str | None = None
