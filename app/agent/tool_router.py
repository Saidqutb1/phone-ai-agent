from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from app.agent.schemas import (
    ComparePhonesArgs,
    FindPriceExtremeArgs,
    GetPhoneDetailsArgs,
    ListPriceExtremesArgs,
    SearchPhonesArgs,
)
from app.tools.phone_tools import PhoneTools


ToolExecutor = Callable[..., Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    schema_model: type[BaseModel]
    executor: ToolExecutor

    def to_prompt_payload(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "arguments_schema": self.schema_model.model_json_schema(),
        }


class ToolRouter:
    def __init__(self, phone_tools: PhoneTools) -> None:
        self._tools: dict[str, ToolDefinition] = {
            "search_phones": ToolDefinition(
                name="search_phones",
                description="Search phones from database by brand, price, usage type, RAM, and storage.",
                schema_model=SearchPhonesArgs,
                executor=phone_tools.search_phones,
            ),
            "get_phone_details": ToolDefinition(
                name="get_phone_details",
                description="Get full database details for one phone by id or model name.",
                schema_model=GetPhoneDetailsArgs,
                executor=phone_tools.get_phone_details,
            ),
            "compare_phones": ToolDefinition(
                name="compare_phones",
                description="Compare multiple phone models from the database.",
                schema_model=ComparePhonesArgs,
                executor=phone_tools.compare_phones,
            ),
            "list_price_extremes": ToolDefinition(
                name="list_price_extremes",
                description="List the cheapest and most expensive phones from the database.",
                schema_model=ListPriceExtremesArgs,
                executor=phone_tools.list_price_extremes,
            ),
            "find_price_extreme": ToolDefinition(
                name="find_price_extreme",
                description="Find one cheapest or most expensive phone from the database with optional filters like brand, RAM, storage, and budget.",
                schema_model=FindPriceExtremeArgs,
                executor=phone_tools.find_price_extreme,
            ),
        }

    def catalog(self) -> list[dict[str, Any]]:
        return [tool.to_prompt_payload() for tool in self._tools.values()]

    async def execute(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self._tools:
            raise ValueError(f"Unknown tool: {name}")

        tool = self._tools[name]
        validated = tool.schema_model.model_validate(arguments)
        normalized_arguments = validated.model_dump(exclude_none=True)
        result = await tool.executor(**normalized_arguments)
        return {
            "tool": name,
            "arguments": normalized_arguments,
            "result": result,
        }
