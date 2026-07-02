from app.agent.shopping_agent import ShoppingAgent


def test_extract_detail_model_handles_uzbek_text_with_apostrophes() -> None:
    model = ShoppingAgent._extract_detail_model(
        "Menga Xiaomi Redmi Note 13 to'g'risida to'liqroq malummot bera olasizmi?"
    )

    assert model == "Xiaomi Redmi Note 13"


def test_recent_preference_context_reads_only_recent_explicit_filters() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]

    preferences = agent._build_recent_preference_context(
        recent_messages=[
            {"role": "assistant", "content": "Mana mos variantlar:"},
            {"role": "user", "content": "Qanasa smartfon maslahat berishing mumkin? Meni budjetim 4000000 so'm"},
            {"role": "user", "content": "Menga Xiaomi Redmi Note 13 to'g'risida to'liqroq malummot bera olasizmi?"}
        ]
    )

    assert preferences["max_budget"] == 4_000_000
    assert preferences["preferred_brand"] == "Xiaomi"
    assert preferences["min_storage"] is None


def test_search_filters_use_only_current_message_preferences() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]

    current_preferences = agent._extract_preferences(
        "Qanasa smartfon maslahat berishing mumkin? Meni budjetim 4000000 so'm"
    )

    filters = agent._search_filters_from_preferences(current_preferences)

    assert filters == {"max_price": 4_000_000}


def test_detects_gibberish_input() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]

    assert agent._is_gibberish("офалрфшгктфотвалгдфшкщлоафлдаршкграфлоалофыралфоыартгкотаватрдфыкраглд")


def test_detects_off_topic_question() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]

    assert agent._is_off_topic("Самая большая гора в мире?")


def test_detects_extreme_price_query() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]

    assert agent._extract_price_extremes_limit("Расскажите про самые дорогие и самые дешевые смартфоны в магазине") == 3


def test_extract_preferences_maps_iphone_russian_brand_name() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]

    preferences = agent._extract_preferences("А какой у вас самый дешевый Айфон?")

    assert preferences["preferred_brand"] == "Apple"


def test_fallback_uses_price_extremes_with_brand_for_cheapest_iphone() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]
    current_preferences = agent._extract_preferences("А какой у вас самый дешевый Айфон?")

    decision = agent._fallback_decision(
        telegram_id=1,
        user_message="А какой у вас самый дешевый Айфон?",
        language="ru",
        current_message_preferences=current_preferences,
        recent_messages=[],
        tool_results=[],
    )

    assert decision.action == "tool_call"
    assert decision.tool == "find_price_extreme"
    assert decision.arguments == {"direction": "cheapest", "brand": "Apple"}


def test_fallback_uses_single_extreme_with_storage_filter() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]
    current_preferences = agent._extract_preferences("А какой у вас самый дешевый смартфон с памятью 256 гб?")

    decision = agent._fallback_decision(
        telegram_id=1,
        user_message="А какой у вас самый дешевый смартфон с памятью 256 гб?",
        language="ru",
        current_message_preferences=current_preferences,
        recent_messages=[],
        tool_results=[],
    )

    assert decision.action == "tool_call"
    assert decision.tool == "find_price_extreme"
    assert decision.arguments == {"direction": "cheapest", "min_storage": 256}


def test_detail_followup_uses_recent_phone_model() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]

    decision = agent._fallback_decision(
        telegram_id=1,
        user_message="Хочу. Можете рассказать подробнее?",
        language="ru",
        current_message_preferences=agent._extract_preferences("Хочу. Можете рассказать подробнее?"),
        recent_messages=[
            {
                "role": "assistant",
                "content": "Самый дешёвый вариант: Apple iPhone 13 — 7,800,000 сум.\nRAM 4 GB, процессор A15 Bionic, камера 12+12 MP, батарея 3240 mAh."
            }
        ],
        tool_results=[],
    )

    assert decision.action == "tool_call"
    assert decision.tool == "get_phone_details"
    assert decision.arguments == {"model": "Apple iPhone 13"}


def test_single_extreme_uses_recent_storage_for_same_memory_followup() -> None:
    agent = ShoppingAgent(gemini_client=None, tool_router=None)  # type: ignore[arg-type]

    decision = agent._fallback_decision(
        telegram_id=1,
        user_message="А какой самый дешевый айфон с такой же памятью?",
        language="ru",
        current_message_preferences=agent._extract_preferences("А какой самый дешевый айфон с такой же памятью?"),
        recent_messages=[
            {
                "role": "assistant",
                "content": "Самый дешёвый вариант: Poco M6 Pro — 2,900,000 сум.\nПамять: 256 GB.\nRAM 8 GB, процессор Helio G99 Ultra, камера 64+8+2 MP, батарея 5000 mAh."
            }
        ],
        tool_results=[],
    )

    assert decision.action == "tool_call"
    assert decision.tool == "find_price_extreme"
    assert decision.arguments == {"direction": "cheapest", "brand": "Apple", "min_storage": 256}


def test_compare_extractor_ignores_detail_request_with_price() -> None:
    models = ShoppingAgent._extract_compare_models("Сможете рассказать подробно про Apple iPhone 13 — 7,800,000 сум.")

    assert models == []
