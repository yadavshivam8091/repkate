"""Connector-service execution contract stored in the capability catalog."""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, ConfigDict, Field, model_validator


class CapabilityExecutor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    runner: str = Field(min_length=1, max_length=120)
    provider: str = Field(min_length=1, max_length=120)
    action: str = Field(min_length=1, max_length=160)
    input_map: dict[str, str]
    output_map: dict[str, str]
    #: POLLING | WEBHOOK — present only on triggers, where HOW the provider
    #: delivers the event is part of running it.
    trigger_type: str | None = Field(default=None, max_length=40)


class CapabilityExecutionDefinition(BaseModel):
    """Exact document fetched lazily by the connector service."""

    model_config = ConfigDict(extra="forbid")

    capability_ref: str = Field(min_length=5, max_length=240)
    version: str = Field(pattern=r"^[1-9][0-9]*$", max_length=40)
    provider: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$", max_length=120)
    action: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$", max_length=160)
    connection: str = Field(min_length=1, max_length=40)
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    executor: CapabilityExecutor
    enabled: bool = True

    @model_validator(mode="after")
    def validate_contract(self) -> CapabilityExecutionDefinition:
        # The ref's LEADING segment is its category, and that is not always
        # "connector" — built-ins carry their own (transform.jsonata.apply,
        # logic.condition.evaluate). What must hold is that the ref identifies
        # this provider and action, so a mismatch cannot route work elsewhere.
        suffix = f".{self.provider}.{self.action}"
        if not self.capability_ref.endswith(suffix):
            raise ValueError(f"capability_ref must end with {suffix!r}")
        try:
            Draft202012Validator.check_schema(self.input_schema)
            Draft202012Validator.check_schema(self.output_schema)
        except SchemaError as exc:
            raise ValueError(f"invalid JSON Schema: {exc.message}") from exc
        return self
