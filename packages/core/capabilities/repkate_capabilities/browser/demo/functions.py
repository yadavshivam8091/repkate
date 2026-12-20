"""Demo browser capability declarations — a public, no-login download."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, Field, WithJsonSchema
from repkate_contracts import ARTIFACT_KIND, CapabilityIntent
from repkate_contracts import Artifact as ContractArtifact

from ...base import action

Artifact = Annotated[
    ContractArtifact,
    WithJsonSchema(ContractArtifact.model_json_schema()),
    Field(json_schema_extra={"kind": ARTIFACT_KIND}),
]


class DownloadPublicFileIn(BaseModel):
    dataset: str = Field(default="public_dataset", min_length=1)


class DownloadStepOutputs(BaseModel):
    """Matches the browser.scripted@v1 executor's actual return shape exactly —
    ``{"outputs": {<into>: <filename>}, "artifacts": [...]}`` — so a downstream
    ``{{ steps.<id>.output.outputs.<into> }}`` ref validates AND resolves."""

    downloaded_file: str


class DownloadPublicFileOut(BaseModel):
    outputs: DownloadStepOutputs
    artifacts: list[Artifact] = Field(default_factory=list)


class ReadPageHeadingIn(BaseModel):
    pass


class AgentStepOutputs(BaseModel):
    """Free-form: an agent's outputs come from whatever the model returns."""

    model_config = {"extra": "allow"}

    heading: str | None = None


class ReadPageHeadingOut(BaseModel):
    """Matches browser.execute@v1's actual return shape (unified.py) —
    {"outputs": {...}, "artifacts": [...], "strategy": <str>} — not the
    scripted-only shape, since this step has no recipe and can only run
    through the agent tier."""

    outputs: AgentStepOutputs = Field(default_factory=AgentStepOutputs)
    artifacts: list[Artifact] = Field(default_factory=list)
    strategy: str = ""


class DemoConnector:
    category = "browser"
    name = "demo"
    connection = "none"
    runner = "browser"

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Download a known public demonstration file in a browser.",
            use_for=["Exercise the public browser download workflow without authentication"],
            not_for=["Download arbitrary private files", "Authenticate to a website"],
        ),
        tags=["browser", "demo", "download", "artifact"],
    )
    async def download_public_file(
        self, params: DownloadPublicFileIn, ctx: Any
    ) -> DownloadPublicFileOut:
        raise NotImplementedError("demo.download_public_file requires browser.download@v1")

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Read the heading from a public demonstration web page.",
            use_for=["Exercise agent-based extraction from a public demo page"],
            not_for=["General website automation", "Download files", "Perform calculations"],
        ),
        tags=["browser", "demo", "extract", "heading"],
    )
    async def read_page_heading(self, params: ReadPageHeadingIn, ctx: Any) -> ReadPageHeadingOut:
        raise NotImplementedError("demo.read_page_heading has no recipe — agent tier only")
