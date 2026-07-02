from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class SearchPhonesArgs(BaseModel):
    brand: str | None = None
    max_price: int | None = None
    min_price: int | None = None
    usage_type: Literal["gaming", "camera", "battery", "study", "work", "balanced"] | None = None
    min_ram: int | None = None
    min_storage: int | None = None


class GetPhoneDetailsArgs(BaseModel):
    phone_id: int | None = None
    model: str | None = None

    @model_validator(mode="after")
    def validate_payload(self) -> "GetPhoneDetailsArgs":
        if self.phone_id is None and not self.model:
            raise ValueError("phone_id or model is required")
        return self


class ComparePhonesArgs(BaseModel):
    models: list[str] = Field(min_length=2)


class ListPriceExtremesArgs(BaseModel):
    limit: int = Field(default=3, ge=1, le=5)
    brand: str | None = None


class FindPriceExtremeArgs(BaseModel):
    direction: Literal["cheapest", "expensive"]
    brand: str | None = None
    max_price: int | None = None
    min_price: int | None = None
    min_ram: int | None = None
    min_storage: int | None = None


class AgentDecision(BaseModel):
    action: Literal["tool_call", "clarify", "final"]
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    message: str | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> "AgentDecision":
        if self.action == "tool_call" and not self.tool:
            raise ValueError("tool is required for tool_call action")
        if self.action in {"clarify", "final"} and not self.message:
            raise ValueError("message is required for clarify/final action")
        return self


class AgentTurnResult(BaseModel):
    kind: Literal["clarify", "final"]
    message: str
    tool_results: list[dict[str, Any]] = Field(default_factory=list)
    used_fallback: bool = False
