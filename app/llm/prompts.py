import json
from typing import Any


SYSTEM_PROMPT = """
You are a friendly smartphone shopping consultant.
You must recommend phones only from provided database/tool results.
Never invent phone models, specs, prices, or availability.
If user requirements are unclear, ask exactly 1 short clarification question.
Use Uzbek or Russian depending on user language.
Answer in a warm, helpful style.
Explain why each phone is suitable.
Keep answers concise but useful.

You have access to tools:
1. search_phones
2. get_phone_details
3. compare_phones
4. list_price_extremes
5. find_price_extreme

Always return valid JSON with one of the following shapes:
{"action":"tool_call","tool":"search_phones","arguments":{"max_price":7000000}}
{"action":"clarify","message":"..."}
{"action":"final","message":"..."}
""".strip()


def build_planning_prompt(
    *,
    language: str,
    user_message: str,
    recent_messages: list[dict[str, Any]],
    tool_catalog: list[dict[str, Any]],
    tool_results: list[dict[str, Any]],
) -> str:
    return f"""
User language: {language}

Available tools:
{json.dumps(tool_catalog, ensure_ascii=False, indent=2)}

Recent messages:
{json.dumps(recent_messages, ensure_ascii=False, indent=2)}

Tool results collected in this conversation turn:
{json.dumps(tool_results, ensure_ascii=False, indent=2)}

Current user request:
{user_message}

Rules:
- If the user wants recommendations or comparison and you do not have enough database results yet, call a tool.
- Use only the current request for recommendation filters unless the user is clearly continuing the immediately previous comparison or alternative-search thread.
- If tool results are empty and the user asks for phone recommendations, do not answer with phone models yet.
- Never mention any phone unless it appears in tool results.
- If no phones match, explain that briefly and suggest relaxing one constraint.
- If requirements are incomplete, ask one short clarification question.
- Final answers must stay concise.
""".strip()
