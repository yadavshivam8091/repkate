"""Typed Google Docs action contracts."""

from pydantic import BaseModel, Field


class CreateDocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=512)


class CreateDocumentOut(BaseModel):
    document_id: str
    title: str
