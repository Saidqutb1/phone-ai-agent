import logging
import re
from typing import Any

from pydantic import ValidationError

from app.agent.schemas import AgentDecision, AgentTurnResult
from app.agent.tool_router import ToolRouter
from app.i18n import tr
from app.llm.gemini_client import GeminiClient, GeminiClientError
from app.llm.prompts import SYSTEM_PROMPT, build_planning_prompt

logger = logging.getLogger(__name__)


class ShoppingAgent:
    def __init__(self, gemini_client: GeminiClient, tool_router: ToolRouter) -> None:
        self.gemini_client = gemini_client
        self.tool_router = tool_router

    async def run(
        self,
        *,
        telegram_id: int,
        user_message: str,
        language: str,
        recent_messages: list[dict[str, Any]],
    ) -> AgentTurnResult:
        tool_results: list[dict[str, Any]] = []
        used_fallback = False
        current_message_preferences = self._extract_preferences(user_message)

        for _ in range(4):
            decision: AgentDecision
            heuristic_decision = self._heuristic_decision(
                telegram_id=telegram_id,
                user_message=user_message,
                language=language,
                current_message_preferences=current_message_preferences,
                recent_messages=recent_messages,
                tool_results=tool_results,
            )
            if heuristic_decision is not None:
                decision = heuristic_decision
                used_fallback = True
            else:
                try:
                    decision = await self._decide_with_gemini(
                        language=language,
                        user_message=user_message,
                        recent_messages=recent_messages,
                        tool_results=tool_results,
                    )
                except (GeminiClientError, ValidationError, ValueError) as exc:
                    logger.warning("Gemini decision failed, using fallback: %s", exc)
                    decision = self._fallback_decision(
                        telegram_id=telegram_id,
                        user_message=user_message,
                        language=language,
                        current_message_preferences=current_message_preferences,
                        recent_messages=recent_messages,
                        tool_results=tool_results,
                    )
                    used_fallback = True

            if decision.action == "tool_call":
                try:
                    execution = await self.tool_router.execute(decision.tool or "", decision.arguments)
                except Exception as exc:
                    logger.warning("Tool execution failed, switching to fallback: %s", exc)
                    decision = self._fallback_decision(
                        telegram_id=telegram_id,
                        user_message=user_message,
                        language=language,
                        current_message_preferences=current_message_preferences,
                        recent_messages=recent_messages,
                        tool_results=tool_results,
                    )
                    used_fallback = True
                    if decision.action == "tool_call":
                        execution = await self.tool_router.execute(decision.tool or "", decision.arguments)
                    elif decision.action == "clarify":
                        return AgentTurnResult(
                            kind="clarify",
                            message=decision.message or self._clarify_message(language),
                            tool_results=tool_results,
                            used_fallback=used_fallback,
                        )
                    else:
                        return AgentTurnResult(
                            kind="final",
                            message=decision.message or self._empty_answer(language),
                            tool_results=tool_results,
                            used_fallback=used_fallback,
                        )
                tool_results.append(execution)
                continue

            if decision.action == "clarify":
                return AgentTurnResult(
                    kind="clarify",
                    message=decision.message or self._clarify_message(language),
                    tool_results=tool_results,
                    used_fallback=used_fallback,
                )

            return AgentTurnResult(
                kind="final",
                message=decision.message or self._empty_answer(language),
                tool_results=tool_results,
                used_fallback=used_fallback,
            )

        return AgentTurnResult(
            kind="clarify",
            message=self._clarify_message(language),
            tool_results=tool_results,
            used_fallback=used_fallback,
        )

    async def _decide_with_gemini(
        self,
        *,
        language: str,
        user_message: str,
        recent_messages: list[dict[str, Any]],
        tool_results: list[dict[str, Any]],
    ) -> AgentDecision:
        prompt = build_planning_prompt(
            language=language,
            user_message=user_message,
            recent_messages=recent_messages,
            tool_catalog=self.tool_router.catalog(),
            tool_results=tool_results,
        )
        payload = await self.gemini_client.generate_json(SYSTEM_PROMPT, prompt)
        return AgentDecision.model_validate(payload)

    def _fallback_decision(
        self,
        *,
        telegram_id: int,
        user_message: str,
        language: str,
        current_message_preferences: dict[str, Any],
        recent_messages: list[dict[str, Any]],
        tool_results: list[dict[str, Any]],
    ) -> AgentDecision:
        if tool_results:
            last_result = tool_results[-1]
            tool_name = last_result["tool"]
            if tool_name in {"search_phones", "compare_phones", "get_phone_details", "list_price_extremes", "find_price_extreme"}:
                return AgentDecision(
                    action="final",
                    message=self._format_tool_answer(
                        language=language,
                        user_message=user_message,
                        tool_name=tool_name,
                        tool_payload=last_result["result"],
                    ),
                )

        compare_models = self._extract_compare_models(user_message)
        if len(compare_models) >= 2:
            return AgentDecision(
                action="tool_call",
                tool="compare_phones",
                arguments={"models": compare_models[:4]},
            )

        single_extreme_direction = self._extract_single_price_extreme_direction(user_message)
        if single_extreme_direction is not None:
            return AgentDecision(
                action="tool_call",
                tool="find_price_extreme",
                arguments=self._build_single_price_extreme_arguments(
                    direction=single_extreme_direction,
                    preferences=current_message_preferences,
                    recent_messages=recent_messages,
                    user_message=user_message,
                ),
            )

        extreme_price_limit = self._extract_price_extremes_limit(user_message)
        if extreme_price_limit is not None:
            return AgentDecision(
                action="tool_call",
                tool="list_price_extremes",
                arguments={
                    "limit": extreme_price_limit,
                    **({"brand": current_message_preferences["preferred_brand"]} if current_message_preferences.get("preferred_brand") else {}),
                },
            )

        if self._is_gibberish(user_message):
            return AgentDecision(action="clarify", message=self._nonsense_message(language))

        if self._needs_currency_clarification(user_message, current_message_preferences):
            return AgentDecision(
                action="clarify",
                message=self._budget_currency_clarification(language),
            )

        detail_model = self._extract_detail_model(user_message)
        if detail_model is not None:
            return AgentDecision(
                action="tool_call",
                tool="get_phone_details",
                arguments={"model": detail_model},
            )

        if self._is_detail_followup(user_message):
            recent_model = self._find_recent_phone_model(recent_messages)
            if recent_model is not None:
                return AgentDecision(
                    action="tool_call",
                    tool="get_phone_details",
                    arguments={"model": recent_model},
                )

        if self._is_compare_followup(user_message, current_message_preferences, recent_messages):
            recent_compare_models = self._find_recent_compare_models(recent_messages)
            if len(recent_compare_models) >= 2:
                return AgentDecision(
                    action="tool_call",
                    tool="compare_phones",
                    arguments={"models": recent_compare_models[:4]},
                )

        recent_preferences = self._build_recent_preference_context(recent_messages)
        all_variants_filters = self._all_variants_filters(user_message, recent_preferences)
        if all_variants_filters is not None:
            return AgentDecision(action="tool_call", tool="search_phones", arguments=all_variants_filters)

        alternative_filters = self._alternative_followup_filters(user_message, recent_preferences, recent_messages)
        if alternative_filters is not None:
            return AgentDecision(action="tool_call", tool="search_phones", arguments=alternative_filters)

        search_filters = self._search_filters_from_preferences(current_message_preferences)
        if self._should_search(search_filters):
            return AgentDecision(action="tool_call", tool="search_phones", arguments=search_filters)

        if self._is_off_topic(user_message):
            return AgentDecision(action="clarify", message=self._domain_redirect_message(language))

        return AgentDecision(action="clarify", message=self._clarify_message(language))

    def _heuristic_decision(
        self,
        *,
        telegram_id: int,
        user_message: str,
        language: str,
        current_message_preferences: dict[str, Any],
        recent_messages: list[dict[str, Any]],
        tool_results: list[dict[str, Any]],
    ) -> AgentDecision | None:
        if tool_results:
            return None

        compare_models = self._extract_compare_models(user_message)
        if len(compare_models) >= 2:
            return AgentDecision(
                action="tool_call",
                tool="compare_phones",
                arguments={"models": compare_models[:4]},
            )

        single_extreme_direction = self._extract_single_price_extreme_direction(user_message)
        if single_extreme_direction is not None:
            return AgentDecision(
                action="tool_call",
                tool="find_price_extreme",
                arguments=self._build_single_price_extreme_arguments(
                    direction=single_extreme_direction,
                    preferences=current_message_preferences,
                    recent_messages=recent_messages,
                    user_message=user_message,
                ),
            )

        extreme_price_limit = self._extract_price_extremes_limit(user_message)
        if extreme_price_limit is not None:
            return AgentDecision(
                action="tool_call",
                tool="list_price_extremes",
                arguments={
                    "limit": extreme_price_limit,
                    **({"brand": current_message_preferences["preferred_brand"]} if current_message_preferences.get("preferred_brand") else {}),
                },
            )

        recent_preferences = self._build_recent_preference_context(recent_messages)
        all_variants_filters = self._all_variants_filters(user_message, recent_preferences)
        if all_variants_filters is not None:
            return AgentDecision(
                action="tool_call",
                tool="search_phones",
                arguments=all_variants_filters,
            )

        detail_model = self._extract_detail_model(user_message)
        if detail_model is not None:
            return AgentDecision(
                action="tool_call",
                tool="get_phone_details",
                arguments={"model": detail_model},
            )

        if self._is_detail_followup(user_message):
            recent_model = self._find_recent_phone_model(recent_messages)
            if recent_model is not None:
                return AgentDecision(
                    action="tool_call",
                    tool="get_phone_details",
                    arguments={"model": recent_model},
                )

        if self._is_compare_followup(user_message, current_message_preferences, recent_messages):
            recent_compare_models = self._find_recent_compare_models(recent_messages)
            if len(recent_compare_models) >= 2:
                return AgentDecision(
                    action="tool_call",
                    tool="compare_phones",
                    arguments={"models": recent_compare_models[:4]},
                )

        alternative_filters = self._alternative_followup_filters(user_message, recent_preferences, recent_messages)
        if alternative_filters is not None:
            return AgentDecision(
                action="tool_call",
                tool="search_phones",
                arguments=alternative_filters,
            )

        if self._needs_currency_clarification(user_message, current_message_preferences):
            return AgentDecision(action="clarify", message=self._budget_currency_clarification(language))

        search_filters = self._search_filters_from_preferences(current_message_preferences)
        if search_filters and (
            current_message_preferences.get("preferred_brand") is not None
            or current_message_preferences.get("max_budget") is not None
            or current_message_preferences.get("usage_type") is not None
            or current_message_preferences.get("min_storage") is not None
            or current_message_preferences.get("min_ram") is not None
        ):
            return AgentDecision(action="tool_call", tool="search_phones", arguments=search_filters)

        if self._is_off_topic(user_message):
            return AgentDecision(action="clarify", message=self._domain_redirect_message(language))

        return None

    def _should_search(self, search_filters: dict[str, Any]) -> bool:
        return bool(search_filters)

    def _search_filters_from_preferences(self, extracted_preferences: dict[str, Any]) -> dict[str, Any]:
        filters = {
            "brand": extracted_preferences.get("preferred_brand"),
            "max_price": extracted_preferences.get("max_budget"),
            "usage_type": extracted_preferences.get("usage_type"),
            "min_ram": extracted_preferences.get("min_ram"),
            "min_storage": extracted_preferences.get("min_storage"),
        }
        return {key: value for key, value in filters.items() if value is not None}

    @staticmethod
    def _build_single_price_extreme_arguments(
        *,
        direction: str,
        preferences: dict[str, Any],
        recent_messages: list[dict[str, Any]],
        user_message: str,
    ) -> dict[str, Any]:
        arguments = {
            "direction": direction,
            "brand": preferences.get("preferred_brand"),
            "max_price": preferences.get("max_budget"),
            "min_ram": preferences.get("min_ram"),
            "min_storage": preferences.get("min_storage"),
        }
        if arguments.get("min_storage") is None and ShoppingAgent._asks_same_storage(user_message):
            recent_storage = ShoppingAgent._find_recent_phone_storage(recent_messages)
            if recent_storage is not None:
                arguments["min_storage"] = recent_storage
        return {key: value for key, value in arguments.items() if value is not None}

    @classmethod
    def _asks_same_storage(cls, text: str) -> bool:
        normalized = cls._normalize_text(text).lower()
        return any(
            phrase in normalized
            for phrase in (
                "такой же память",
                "такой же памяти",
                "с такой же памятью",
                "same memory",
                "xuddi shu xotira",
                "shu xotira",
            )
        )

    @classmethod
    def _is_detail_followup(cls, text: str) -> bool:
        normalized = cls._normalize_text(text).lower()
        return any(
            phrase in normalized
            for phrase in (
                "расскажите подробнее",
                "расскажи подробнее",
                "можете рассказать подробнее",
                "подробнее",
                "подробней",
                "batafsil ayt",
                "batafsilroq ayt",
                "batafsilroq",
                "to'liqroq",
                "xочу",
                "хочу",
            )
        )

    @classmethod
    def _find_recent_phone_model(cls, recent_messages: list[dict[str, Any]]) -> str | None:
        for message in reversed(recent_messages):
            if message.get("role") != "assistant":
                continue
            content = cls._normalize_text(str(message.get("content", "")))
            match = re.search(
                r"(?i)\b(samsung|apple|iphone|xiaomi|redmi|poco|realme|honor|vivo)\b[^—\n]+?(?=\s+[—-]\s*[\d,\s]+\s*сум)",
                content,
            )
            if match:
                return match.group(0).strip(" .")
        return None

    @classmethod
    def _find_recent_phone_storage(cls, recent_messages: list[dict[str, Any]]) -> int | None:
        for message in reversed(recent_messages):
            if message.get("role") != "assistant":
                continue
            content = cls._normalize_text(str(message.get("content", "")))
            slash_match = re.search(r"(?i)ram/(?:память|storage):\s*\d{1,2}/(\d{2,4})\s*gb", content)
            if slash_match:
                return int(slash_match.group(1))
            memory_match = re.search(r"(?i)(?:память|xotira):\s*(\d{2,4})\s*gb", content)
            if memory_match:
                return int(memory_match.group(1))
        return None

    @classmethod
    def _extract_single_price_extreme_direction(cls, text: str) -> str | None:
        normalized = cls._normalize_text(text).lower()
        cheapest_markers = (
            "самый дешевый",
            "самый дешёвый",
            "eng arzon",
        )
        expensive_markers = (
            "самый дорогой",
            "eng qimmat",
        )
        if any(marker in normalized for marker in cheapest_markers) and not any(
            marker in normalized for marker in ("самые дешевые", "самые дешёвые")
        ):
            return "cheapest"
        if any(marker in normalized for marker in expensive_markers) and "самые дорогие" not in normalized:
            return "expensive"
        return None

    @classmethod
    def _extract_price_extremes_limit(cls, text: str) -> int | None:
        normalized = cls._normalize_text(text).lower()
        if not any(
            phrase in normalized
            for phrase in (
                "самые дешевые",
                "самые дешёвые",
                "самые дорогие",
                "arzon telefonlar",
                "qimmat telefonlar",
            )
        ):
            return None
        if not cls._is_phone_domain_message(normalized):
            return None
        return 3

    @classmethod
    def _is_gibberish(cls, text: str) -> bool:
        normalized = cls._normalize_text(text).strip().lower()
        if len(normalized) < 12 or any(char.isdigit() for char in normalized):
            return False
        tokens = re.findall(r"[a-zа-яёўқғҳ']+", normalized)
        if not tokens:
            return False
        if any(cls._is_domain_token(token) for token in tokens):
            return False
        return len(tokens) == 1 and len(tokens[0]) >= 20

    @classmethod
    def _is_off_topic(cls, text: str) -> bool:
        normalized = cls._normalize_text(text).strip().lower()
        if len(normalized) < 3:
            return False
        if cls._is_phone_domain_message(normalized):
            return False

        off_topic_markers = (
            "самая большая",
            "что такое",
            "кто такой",
            "кто такая",
            "какая гора",
            "какой город",
            "столица",
            "гора",
            "погода",
            "история",
            "математика",
            "weather",
            "mountain",
            "capital of",
            "what is",
            "who is",
        )
        return "?" in normalized or any(marker in normalized for marker in off_topic_markers)

    @classmethod
    def _is_phone_domain_message(cls, normalized: str) -> bool:
        domain_markers = (
            "телефон",
            "смартфон",
            "iphone",
            "айфон",
            "samsung",
            "xiaomi",
            "redmi",
            "poco",
            "realme",
            "honor",
            "vivo",
            "apple",
            "камера",
            "батар",
            "памят",
            "оператив",
            "гб",
            "цена",
            "бюджет",
            "сравни",
            "подроб",
            "модель",
            "smartfon",
            "telefon",
            "kamera",
            "batare",
            "xotira",
            "narx",
            "budjet",
            "taqqos",
            "malumot",
            "ma'lumot",
            "to'g'risida",
            "haqida",
        )
        return any(marker in normalized for marker in domain_markers) or any(char.isdigit() for char in normalized)

    @classmethod
    def _is_domain_token(cls, token: str) -> bool:
        return cls._is_phone_domain_message(token)

    def _extract_preferences(self, text: str) -> dict[str, Any]:
        normalized = self._normalize_text(text).lower()
        brands = ["samsung", "apple", "xiaomi", "redmi", "poco", "realme", "honor", "vivo", "iphone", "айфон"]
        brand = next((item for item in brands if item in normalized), None)
        if brand in {"iphone", "айфон"}:
            brand = "Apple"
        elif brand is not None:
            brand = brand.capitalize()

        usage_map = {
            "gaming": ("игр", "gaming", "o'yin", "oyin", "game"),
            "camera": ("камер", "foto", "photo", "surat"),
            "battery": ("батар", "аккум", "заряд", "battery", "quvvat"),
            "study": ("учеб", "студ", "talaba", "study", "o'qish", "oqish"),
            "work": ("работ", "офис", "biznes", "ish", "work"),
            "balanced": ("универс", "balanced", "har taraflama"),
        }
        usage_type = None
        for key, aliases in usage_map.items():
            if any(self._contains_usage_alias(normalized, alias) for alias in aliases):
                usage_type = key
                break

        budget = self._extract_budget(text)
        min_storage = self._extract_storage(text)
        min_ram = self._extract_ram(text)
        notes = (
            text.strip()
            if any(value is not None for value in (brand, budget, usage_type, min_storage, min_ram))
            else None
        )
        return {
            "preferred_brand": brand,
            "max_budget": budget,
            "usage_type": usage_type,
            "min_storage": min_storage,
            "min_ram": min_ram,
            "notes": notes,
        }

    @staticmethod
    def _extract_budget(text: str) -> int | None:
        normalized = ShoppingAgent._normalize_text(text).lower()
        match = re.search(r"(\d[\d\s]*(?:[.,]\d+)?)\s*(млн|миллион|миллиона|миллионов|mln|million)?", normalized)
        if not match:
            return None

        raw_number = match.group(1).replace(" ", "").replace(",", ".")
        try:
            value = float(raw_number)
        except ValueError:
            return None

        unit = match.group(2)
        if unit:
            return int(value * 1_000_000)
        if value < 1000:
            return None
        return int(value)

    @staticmethod
    def _extract_storage(text: str) -> int | None:
        normalized = ShoppingAgent._normalize_text(text).lower()
        match = re.search(r"(\d{2,4})\s*(?:gb|гб|гиз|tb|тб)", normalized)
        if not match:
            return None

        value = int(match.group(1))
        if "tb" in normalized or "тб" in normalized:
            return value * 1024
        if value >= 64:
            return value
        return None

    @staticmethod
    def _extract_ram(text: str) -> int | None:
        patterns = (
            r"ram\s*(\d{1,2})",
            r"(\d{1,2})\s*gb\s*ram",
            r"оператив\w*\s*(\d{1,2})",
            r"(\d{1,2})\s*гб\s*оператив",
        )
        normalized = ShoppingAgent._normalize_text(text).lower()
        for pattern in patterns:
            match = re.search(pattern, normalized)
            if match:
                value = int(match.group(1))
                if 2 <= value <= 32:
                    return value
        return None

    @staticmethod
    def _needs_currency_clarification(text: str, extracted_preferences: dict[str, Any]) -> bool:
        normalized = ShoppingAgent._normalize_text(text).lower()
        currency_markers = ("$", "usd", "dollar", "dollars", "доллар", "долларов", "уе", "у.е")
        return any(marker in normalized for marker in currency_markers) and extracted_preferences.get("max_budget") is None

    @staticmethod
    def _extract_compare_models(text: str) -> list[str]:
        normalized = ShoppingAgent._normalize_text(text).strip()
        lowered = normalized.lower()
        detail_markers = (
            "подробнее",
            "подробно",
            "информация",
            "информацию",
            "расскажите",
            "to'g'risida",
            "haqida",
            "batafsil",
            "to'liq",
        )
        if any(marker in lowered for marker in detail_markers):
            return []
        has_compare_cue = any(token in lowered for token in ("сравни", "compare", "vs", "/compare", "taqqos"))
        looks_like_list = ("," in normalized or " и " in lowered or " hamda " in lowered or " bilan " in lowered) and not any(
            token in lowered for token in ("телефон", "смартфон", "нужен", "kerak", "budjet", "бюджет")
        )
        if not has_compare_cue and not looks_like_list:
            return []

        cleaned = re.sub(r"(?i)(сравни|compare|taqqosla|/compare)", "", normalized)
        parts = re.split(r"\s+vs\s+|,| и | hamda | bilan ", cleaned, flags=re.IGNORECASE)
        models = [part.strip().strip(".") for part in parts if part.strip()]
        return models if len(models) >= 2 else []

    @staticmethod
    def _extract_single_model(text: str) -> str | None:
        normalized = ShoppingAgent._normalize_text(text)
        quoted = re.findall(r"[\"“”]([^\"“”]+)[\"“”]", normalized)
        if quoted:
            return quoted[0].strip()
        return None

    @staticmethod
    def _contains_usage_alias(normalized_text: str, alias: str) -> bool:
        if alias == "ish":
            return bool(re.search(r"(?<![a-zа-я])ish(?![a-zа-я])", normalized_text))
        return alias in normalized_text

    @classmethod
    def _extract_detail_model(cls, text: str) -> str | None:
        normalized = cls._normalize_text(text).strip()
        lowered = normalized.lower()
        detail_markers = (
            "to'g'risida",
            "togrisida",
            "haqida",
            "to'liq",
            "toliq",
            "batafsil",
            "malumot",
            "ma'lumot",
            "malummot",
            "ma lumot",
            "подробнее",
            "подробно",
            "информация",
            "информацию",
            "о модели",
        )
        if not any(marker in lowered for marker in detail_markers):
            return None

        quoted = cls._extract_single_model(text)
        if quoted:
            return quoted

        brand_match = re.search(r"(?i)\b(samsung|apple|iphone|xiaomi|redmi|poco|realme|honor|vivo)\b", normalized)
        if not brand_match:
            return None

        candidate = normalized[brand_match.start():]
        split_patterns = (
            r"(?i)\s+to'g'risida.*$",
            r"(?i)\s+togrisida.*$",
            r"(?i)\s+haqida.*$",
            r"(?i)\s+to'liq.*$",
            r"(?i)\s+batafsil.*$",
            r"(?i)\s+malumot.*$",
            r"(?i)\s+ma'lumot.*$",
            r"(?i)\s+подробнее.*$",
            r"(?i)\s+подробно.*$",
            r"(?i)\s+информац.*$",
            r"(?i)\s+bera.*$",
            r"[?!.].*$",
        )
        for pattern in split_patterns:
            candidate = re.sub(pattern, "", candidate).strip()

        candidate = candidate.strip(" ,.-")
        return candidate or None

    @staticmethod
    def _normalize_text(text: str) -> str:
        return (
            text.replace("’", "'")
            .replace("‘", "'")
            .replace("`", "'")
            .replace("ʼ", "'")
            .replace("ʻ", "'")
            .replace("´", "'")
        )

    def _build_recent_preference_context(self, recent_messages: list[dict[str, Any]]) -> dict[str, Any]:
        merged: dict[str, Any] = {
            "preferred_brand": None,
            "max_budget": None,
            "usage_type": None,
            "min_storage": None,
            "min_ram": None,
            "notes": None,
        }
        for message in reversed(recent_messages):
            if message.get("role") != "user":
                continue
            extracted = self._extract_preferences(str(message.get("content", "")))
            for key in ("preferred_brand", "max_budget", "usage_type", "min_storage", "min_ram"):
                if merged.get(key) is None and extracted.get(key) is not None:
                    merged[key] = extracted[key]
            if merged.get("notes") is None and extracted.get("notes") is not None:
                merged["notes"] = extracted["notes"]
            if all(
                merged.get(key) is not None
                for key in ("preferred_brand", "max_budget", "usage_type")
            ):
                break
        return merged

    def _format_tool_answer(
        self,
        *,
        language: str,
        user_message: str,
        tool_name: str,
        tool_payload: dict[str, Any],
    ) -> str:
        if tool_name == "search_phones":
            return self._format_search_answer(language, user_message, tool_payload)
        if tool_name == "compare_phones":
            return self._format_compare_answer(language, user_message, tool_payload)
        if tool_name == "get_phone_details":
            return self._format_detail_answer(language, tool_payload)
        if tool_name == "list_price_extremes":
            return self._format_price_extremes_answer(language, tool_payload)
        if tool_name == "find_price_extreme":
            return self._format_single_price_extreme_answer(language, tool_payload)
        return self._empty_answer(language)

    def _format_search_answer(self, language: str, user_message: str, payload: dict[str, Any]) -> str:
        phones = payload.get("phones", [])
        if not phones:
            alternatives = payload.get("alternatives", [])
            if alternatives:
                return self._format_alternative_search_answer(language, alternatives)
            return tr(language, "search_no_match")

        usage_type = self._extract_preferences(user_message).get("usage_type") or "balanced"
        header = tr(language, "search_header")
        lines = [header]
        for index, phone in enumerate(phones[:3], start=1):
            name = f"{phone['brand']} {phone['model']}"
            reason = self._build_phone_reason(phone, usage_type, language)
            lines.append(f"{index}. {name} — {phone['price']:,} сум. {reason}")
        if len(phones) >= 2:
            closing = tr(language, "search_closing_compare")
        else:
            closing = tr(language, "search_closing_detail")
        lines.append(closing)
        return "\n".join(lines)

    def _format_alternative_search_answer(
        self,
        language: str,
        alternatives: list[dict[str, Any]],
    ) -> str:
        lines = [tr(language, "alternative_header")]
        for item in alternatives[:3]:
            phone = item["phone"]
            name = f"{phone['brand']} {phone['model']}"
            reason = self._describe_alternative_reason(language, str(item.get("reason", "")), phone)
            lines.append(f"- {name} — {phone['price']:,} сум. {reason}")
        lines.append(tr(language, "alternative_footer"))
        return "\n".join(lines)

    @staticmethod
    def _describe_alternative_reason(language: str, reason: str, phone: dict[str, Any]) -> str:
        if reason == "slightly_higher_budget":
            return tr(language, "alt_slightly_higher_budget")
        if reason == "lower_storage_same_brand":
            return tr(language, "alt_lower_storage_same_brand", storage=phone["storage"])
        if reason == "same_budget_other_brands":
            return tr(language, "alt_same_budget_other_brands")
        if reason == "same_budget_lower_storage":
            return tr(language, "alt_same_budget_lower_storage", storage=phone["storage"])
        return tr(language, "alt_close_match")

    def _format_compare_answer(self, language: str, user_message: str, payload: dict[str, Any]) -> str:
        phones = payload.get("phones", [])
        if len(phones) < 2:
            return tr(language, "compare_not_enough")

        usage_type = self._extract_preferences(user_message).get("usage_type")
        if usage_type in {"battery", "camera", "gaming", "work"}:
            return self._format_compare_winner_answer(language, phones, usage_type)

        lines = [tr(language, "compare_header")]
        for phone in phones[:3]:
            name = f"{phone['brand']} {phone['model']}"
            summary = tr(language, "compare_summary", **phone)
            lines.append(f"- {name}: {summary}")
        lines.append(tr(language, "compare_followup_question"))
        return "\n".join(lines)

    @staticmethod
    def _is_compare_followup(
        user_message: str,
        current_message_preferences: dict[str, Any],
        recent_messages: list[dict[str, Any]],
    ) -> bool:
        normalized = user_message.strip().lower()
        if len(normalized) > 40:
            return False
        if current_message_preferences.get("usage_type") not in {"battery", "camera", "gaming", "work"}:
            return False
        return bool(ShoppingAgent._find_recent_compare_models(recent_messages))

    @staticmethod
    def _find_recent_compare_models(recent_messages: list[dict[str, Any]]) -> list[str]:
        for message in reversed(recent_messages):
            if message.get("role") != "user":
                continue
            models = ShoppingAgent._extract_compare_models(str(message.get("content", "")))
            if len(models) >= 2:
                return models
        return []

    def _alternative_followup_filters(
        self,
        user_message: str,
        contextual_preferences: dict[str, Any],
        recent_messages: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        normalized = user_message.strip().lower()
        if not self._has_recent_alternative_response(recent_messages):
            return None

        asks_same_memory = any(
            phrase in normalized
            for phrase in (
                "такой же память",
                "такой же памяти",
                "с такой же памятью",
                "same memory",
                "xuddi shu xotira",
                "shu xotira",
            )
        )
        asks_same_price = any(
            phrase in normalized
            for phrase in (
                "такой же цене",
                "такой же ценой",
                "в этом бюджете",
                "same price",
                "same budget",
                "shu narx",
                "shu budjet",
            )
        )
        asks_more_options = any(
            phrase in normalized
            for phrase in (
                "какие ещё",
                "еще есть",
                "ещё есть",
                "ещё варианты",
                "другие варианты",
                "yana variant",
                "boshqa variant",
            )
        )
        if not (asks_same_memory or asks_same_price or asks_more_options):
            return None

        filters = {
            "max_price": contextual_preferences.get("max_budget"),
            "usage_type": contextual_preferences.get("usage_type"),
            "min_ram": contextual_preferences.get("min_ram"),
        }
        if asks_same_memory or contextual_preferences.get("min_storage") is not None:
            filters["min_storage"] = contextual_preferences.get("min_storage")
        return {key: value for key, value in filters.items() if value is not None}

    @staticmethod
    def _all_variants_filters(
        user_message: str,
        contextual_preferences: dict[str, Any],
    ) -> dict[str, Any] | None:
        normalized = user_message.strip().lower()
        wants_all = any(
            phrase in normalized
            for phrase in (
                "все варианты",
                "все телефоны",
                "все модели",
                "all variants",
                "all phones",
                "barcha variantlar",
                "hamma variantlar",
                "barcha telefonlar",
            )
        )
        if not wants_all:
            return None
        filters = {
            "max_price": contextual_preferences.get("max_budget"),
            "usage_type": contextual_preferences.get("usage_type"),
        }
        return {key: value for key, value in filters.items() if value is not None}

    @staticmethod
    def _has_recent_alternative_response(recent_messages: list[dict[str, Any]]) -> bool:
        for message in reversed(recent_messages[-4:]):
            if message.get("role") != "assistant":
                continue
            content = str(message.get("content", ""))
            if "Точного совпадения в базе нет" in content or "Bazadagi aniq mos variant topilmadi" in content:
                return True
        return False

    def _format_compare_winner_answer(self, language: str, phones: list[dict[str, Any]], usage_type: str) -> str:
        score_field_map = {
            "battery": "battery_score",
            "camera": "camera_score",
            "gaming": "gaming_score",
            "work": "performance_score",
        }
        score_field = score_field_map[usage_type]
        ordered = sorted(phones, key=lambda phone: int(phone.get(score_field, 0)), reverse=True)
        winner = ordered[0]
        runner_up = ordered[1]
        winner_name = f"{winner['brand']} {winner['model']}"
        runner_name = f"{runner_up['brand']} {runner_up['model']}"
        winner_score = winner[score_field]
        runner_score = runner_up[score_field]

        if usage_type == "battery":
            return tr(language, "winner_battery", winner_name=winner_name, runner_name=runner_name, winner_score=winner_score, runner_score=runner_score)
        if usage_type == "camera":
            return tr(language, "winner_camera", winner_name=winner_name, runner_name=runner_name, winner_score=winner_score, runner_score=runner_score)
        if usage_type == "gaming":
            return tr(language, "winner_gaming", winner_name=winner_name, runner_name=runner_name, winner_score=winner_score, runner_score=runner_score)
        return tr(language, "winner_work", winner_name=winner_name, runner_name=runner_name, winner_score=winner_score, runner_score=runner_score)

    def _format_detail_answer(self, language: str, payload: dict[str, Any]) -> str:
        phone = payload.get("phone")
        if not phone:
            return tr(language, "detail_not_found")

        name = f"{phone['brand']} {phone['model']}"
        return tr(language, "detail_template", name=name, **phone)

    def _format_price_extremes_answer(self, language: str, payload: dict[str, Any]) -> str:
        cheapest = payload.get("cheapest", [])
        most_expensive = payload.get("most_expensive", [])
        brand = payload.get("brand")
        if not cheapest and not most_expensive:
            return tr(language, "price_extremes_no_phones")

        header = tr(language, "price_extremes_header_brand", brand=brand) if brand else tr(language, "price_extremes_header_all")
        lines = [header]
        if cheapest:
            lines.append(tr(language, "price_extremes_cheapest"))
            for phone in cheapest:
                lines.append(f"- {phone['brand']} {phone['model']} — {phone['price']:,} сум")
        if most_expensive:
            lines.append(tr(language, "price_extremes_expensive"))
            for phone in most_expensive:
                lines.append(f"- {phone['brand']} {phone['model']} — {phone['price']:,} сум")
        lines.append(tr(language, "price_extremes_closing"))
        return "\n".join(lines)

    def _format_single_price_extreme_answer(self, language: str, payload: dict[str, Any]) -> str:
        phone = payload.get("phone")
        direction = payload.get("direction")
        applied_filters = payload.get("applied_filters", {})
        if not phone:
            return tr(language, "single_extreme_no_match")

        name = f"{phone['brand']} {phone['model']}"
        prefix = tr(language, "single_extreme_prefix_cheapest") if direction == "cheapest" else tr(language, "single_extreme_prefix_expensive")
        details = [f"{prefix}: {name} — {phone['price']:,} сум."]
        if applied_filters.get("min_storage"):
            details.append(tr(language, "single_extreme_storage", storage=phone["storage"]))
        details.append(tr(language, "single_extreme_specs", ram=phone["ram"], processor=phone["processor"], camera=phone["camera"], battery=phone["battery"]))
        details.append(tr(language, "single_extreme_closing"))
        return "\n".join(details)

    @staticmethod
    def _build_phone_reason(phone: dict[str, Any], usage_type: str, language: str) -> str:
        if usage_type == "gaming":
            return tr(language, "reason_gaming", **phone)
        if usage_type == "camera":
            return tr(language, "reason_camera", **phone)
        if usage_type == "battery":
            return tr(language, "reason_battery", **phone)
        if usage_type == "study":
            return tr(language, "reason_study", **phone)
        if usage_type == "work":
            return tr(language, "reason_work", **phone)
        return tr(language, "reason_balanced", **phone)

    @staticmethod
    def _clarify_message(language: str) -> str:
        return tr(language, "clarify_message")

    @staticmethod
    def _budget_currency_clarification(language: str) -> str:
        return tr(language, "budget_currency_clarification")

    @staticmethod
    def _domain_redirect_message(language: str) -> str:
        return tr(language, "domain_redirect_message")

    @staticmethod
    def _nonsense_message(language: str) -> str:
        return tr(language, "nonsense_message")

    @staticmethod
    def _empty_answer(language: str) -> str:
        return tr(language, "empty_answer")
