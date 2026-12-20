"""GST portal capability declarations."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, Field, WithJsonSchema
from repkate_contracts import ARTIFACT_KIND, CapabilityIntent
from repkate_contracts import Artifact as ContractArtifact

from ...base import action
from .connection import GstConnection

Artifact = Annotated[
    ContractArtifact,
    WithJsonSchema(ContractArtifact.model_json_schema()),
    Field(json_schema_extra={"kind": ARTIFACT_KIND}),
]


class GstLoginIn(BaseModel):
    gstin: str = Field(min_length=1)


class GstLoginOut(BaseModel):
    authenticated: bool


class PeriodIn(BaseModel):
    period: str = Field(min_length=1)


class LiabilitySummaryOut(BaseModel):
    liability_summary: dict[str, Any] = Field(default_factory=dict)


class ArtifactOut(BaseModel):
    gstr2b_file: Artifact


class GstConnector:
    category = "browser"
    name = "gst"
    connection = GstConnection()
    runner = "browser"

    @action(
        protocol="internal",
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Authenticate a GST portal browser session for the supplied GSTIN.",
            use_for=["Establish an authenticated GST portal session"],
            not_for=["Download a GST return", "Prepare a return", "Perform general web browsing"],
        ),
        tags=["gst", "browser", "login", "authentication"],
    )
    async def login(self, params: GstLoginIn, ctx: Any) -> GstLoginOut:
        raise NotImplementedError("gst.login requires browser.login/scripted recipe support")

    @action(
        protocol="internal",
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Prepare GSTR-3B liability details for a filing period in the GST portal.",
            use_for=["Prepare GSTR-3B data through the authenticated GST portal"],
            not_for=["Download GSTR-2B", "Send notifications", "General data transformation"],
        ),
        tags=["gst", "browser", "gstr3b", "filing"],
    )
    async def gstr3b_prepare(self, params: PeriodIn, ctx: Any) -> LiabilitySummaryOut:
        raise NotImplementedError("gst.gstr3b_prepare requires browser.scripted@v1")

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Download the GSTR-2B file for a filing period from the GST portal.",
            use_for=["Retrieve a GSTR-2B artifact from the authenticated GST portal"],
            not_for=["Prepare GSTR-3B", "Analyze downloaded data", "Send notifications"],
        ),
        tags=["gst", "browser", "gstr2b", "download", "artifact"],
    )
    async def gstr2b_download(self, params: PeriodIn, ctx: Any) -> ArtifactOut:
        raise NotImplementedError("gst.gstr2b_download requires browser.download@v1")
