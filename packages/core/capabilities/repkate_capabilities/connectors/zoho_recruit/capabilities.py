"""Zoho Recruit native HTTP capabilities."""

from __future__ import annotations

from typing import Any

from repkate_contracts import CapabilityIntent, ConnectorHttpRequest, PermanentError

from ...base import capability
from .._http import first_object_in_list, request_object, required_string
from .connection import ZohoRecruitConnection
from .models import CreateCandidateIn, CreateCandidateOut


class ZohoRecruitConnector:
    category = "connector"
    name = "zoho_recruit"
    connection = ZohoRecruitConnection()
    runner = "native"

    @capability(
        side_effecting=True,
        intent=CapabilityIntent(
            summary="Create a candidate record in Zoho Recruit.",
            use_for=["Hand an applicant from an email or form into an ATS"],
            not_for=["Schedule an interview", "Create an employee in HRMS"],
        ),
        tags=["zoho", "recruit", "ats", "hiring", "candidate"],
    )
    async def create_candidate(self, params: CreateCandidateIn, ctx: Any) -> CreateCandidateOut:
        candidate: dict[str, Any] = {"Last_Name": params.last_name, **params.additional_fields}
        if params.first_name:
            candidate["First_Name"] = params.first_name
        if params.email:
            candidate["Email"] = params.email
        if params.mobile:
            candidate["Mobile"] = params.mobile
        value = await request_object(
            ctx,
            "zoho_recruit",
            ConnectorHttpRequest(
                method="POST",
                path="/Candidates",
                json_body={"data": [candidate]},
                side_effecting=True,
            ),
        )
        record = first_object_in_list("zoho_recruit", value, "data")
        details = record.get("details")
        if not isinstance(details, dict):
            raise PermanentError("zoho_recruit response is missing candidate details")
        return CreateCandidateOut(
            candidate_id=required_string("zoho_recruit", details, "id"),
            status=required_string("zoho_recruit", record, "status"),
            message=record.get("message") if isinstance(record.get("message"), str) else None,
        )
