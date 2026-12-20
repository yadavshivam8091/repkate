"""Deterministic JSONata transform capability."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator
from repkate_contracts import CapabilityIntent, PermanentError

from ...base import action


class JsonataApplyIn(BaseModel):
    expression: str = Field(
        min_length=1,
        description=(
            'A JSONata expression. For arithmetic over the whole input, use "$ * 2" '
            '(with an operator after `$`), never "$.*2".'
        ),
        examples=["$ * 2", '{"full_name": first & " " & last}'],
        json_schema_extra={"pattern": r"^(?!.*\$\s*\.\s*[-+*/%]).+$"},
    )
    input: Any

    @field_validator("expression")
    @classmethod
    def reject_dot_before_root_arithmetic_operator(cls, value: str) -> str:
        if re.search(r"\$\s*\.\s*[-+*/%]", value):
            raise ValueError(
                'Use an operator directly after `$` for root arithmetic, for example "$ * 2".'
            )
        return value


class JsonataApplyOut(BaseModel):
    value: Any = None


class JsonataTransformConnector:
    category = "transform"
    name = "jsonata"
    connection = "none"
    runner = "native"

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Deterministically calculate, reshape, or project JSON data with JSONata.",
            use_for=[
                "Arithmetic calculations such as multiplying or totaling values",
                "Reshape, select, format, or combine JSON fields",
            ],
            not_for=["Ask a human for data", "Call an external API", "Automate a browser"],
        ),
        tags=["transform", "jsonata", "calculation", "arithmetic", "mapping", "reshape"],
    )
    async def apply(self, params: JsonataApplyIn, ctx: Any) -> JsonataApplyOut:
        del ctx
        try:
            import jsonata  # type: ignore[import-untyped]

            value = jsonata.transform(params.expression, params.input, bigint_patch=True)
        except Exception as exc:
            raise PermanentError(f"transform.jsonata.apply failed: {exc}") from exc
        return JsonataApplyOut(value=value)
