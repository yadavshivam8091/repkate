"""Human-in-the-loop capability declarations."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field
from repkate_contracts import CapabilityIntent

from ...base import action


class HumanAnswerOut(BaseModel):
    answer: Any | None = None


class ApprovalIn(BaseModel):
    kind: Literal["approval"] = "approval"
    prompt: str = Field(min_length=1)
    context_json: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=7 * 24 * 60 * 60, gt=0)


class ChoiceIn(BaseModel):
    kind: Literal["choice"] = "choice"
    prompt: str = Field(min_length=1)
    options: list[str] = Field(min_length=1)
    context_json: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=7 * 24 * 60 * 60, gt=0)


class InputIn(BaseModel):
    kind: Literal["input"] = "input"
    prompt: str = Field(min_length=1)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    context_json: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=7 * 24 * 60 * 60, gt=0)


class OtpIn(BaseModel):
    kind: Literal["otp"] = "otp"
    gate_class: Literal["short"] = "short"
    prompt: str = "Enter the OTP to continue"
    checkpoint: str | None = None
    resume_entry: str | None = None
    poll_seconds: float = Field(default=10.0, gt=0)
    timeout_seconds: float = Field(default=5 * 60, gt=0)
    context_json: dict[str, Any] = Field(default_factory=dict)


class BrowserTakeoverIn(BaseModel):
    kind: Literal["browser_takeover"] = "browser_takeover"
    prompt: str = "Take over the browser to continue"
    checkpoint: str | None = None
    resume_entry: str | None = None
    context_json: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=30 * 60, gt=0)


class HumanConnector:
    category = "human"
    name = "human"
    connection = "none"
    runner = "human"

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Pause the workflow and ask a human to approve or reject an action.",
            use_for=["Obtain explicit approval before a gated workflow action"],
            not_for=["Collect arbitrary data", "Perform calculations", "Call an API"],
        ),
        tags=["human", "approval", "gate"],
    )
    async def approval(self, params: ApprovalIn, ctx: Any) -> HumanAnswerOut:
        raise NotImplementedError("human.approval requires human.gate@v1")

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Pause the workflow and ask a human to choose from fixed options.",
            use_for=["Collect a human decision from a predefined option list"],
            not_for=["Perform calculations", "Transform data", "Call an API"],
        ),
        tags=["human", "choice", "gate"],
    )
    async def choice(self, params: ChoiceIn, ctx: Any) -> HumanAnswerOut:
        raise NotImplementedError("human.choice requires human.gate@v1")

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Pause the workflow and ask a human to provide missing runtime data.",
            use_for=["Collect information that cannot be derived automatically"],
            not_for=["Perform calculations", "Transform existing data", "Call an API"],
        ),
        tags=["human", "input", "gate"],
    )
    async def input(self, params: InputIn, ctx: Any) -> HumanAnswerOut:
        raise NotImplementedError("human.input requires human.gate@v1")

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Pause the workflow and ask a human for a short-lived one-time password.",
            use_for=["Complete an OTP challenge during an authenticated operation"],
            not_for=["Collect general input", "Perform calculations", "Store credentials"],
        ),
        tags=["human", "otp", "authentication", "gate"],
    )
    async def otp(self, params: OtpIn, ctx: Any) -> HumanAnswerOut:
        raise NotImplementedError("human.otp requires human.gate@v1")

    @action(
        protocol="internal",
        side_effecting=False,
        intent=CapabilityIntent(
            summary="Pause browser automation and let a human temporarily control the browser.",
            use_for=["Resolve a browser challenge that requires direct human interaction"],
            not_for=["General browser automation", "Perform calculations", "Collect text input"],
        ),
        tags=["human", "browser", "takeover", "gate"],
    )
    async def browser_takeover(self, params: BrowserTakeoverIn, ctx: Any) -> HumanAnswerOut:
        raise NotImplementedError("human.browser_takeover requires human.gate@v1")
