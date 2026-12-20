"""Typed Google Contacts action contracts."""

from pydantic import BaseModel, Field


class CreateContactIn(BaseModel):
    given_name: str = Field(min_length=1, max_length=100)
    family_name: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=320)
    phone_number: str | None = Field(default=None, max_length=32)


class CreateContactOut(BaseModel):
    resource_name: str
    display_name: str | None = None
