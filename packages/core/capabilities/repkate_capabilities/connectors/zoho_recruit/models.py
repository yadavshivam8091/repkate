"""Typed Zoho Recruit action contracts."""

from pydantic import BaseModel, Field


class CreateCandidateIn(BaseModel):
    last_name: str = Field(min_length=1, max_length=255)
    first_name: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    mobile: str | None = Field(default=None, max_length=32)
    additional_fields: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class CreateCandidateOut(BaseModel):
    candidate_id: str
    status: str
    message: str | None = None
