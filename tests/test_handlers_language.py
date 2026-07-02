from app.bot.handlers import _resolve_language
from app.agent.shopping_agent import ShoppingAgent


def test_resolve_language_detects_general_uzbek_latin_text() -> None:
    language = _resolve_language(telegram_language=None, text="Nimaga osmon ko'k rangda?")

    assert language == "uz"


def test_resolve_language_detects_english_text() -> None:
    language = _resolve_language(telegram_language=None, text="What is the cheapest iPhone you have?")

    assert language == "en"


def test_resolve_language_prefers_text_over_telegram_locale() -> None:
    language = _resolve_language(telegram_language="uz", text="Tell me about the cheapest iPhone")

    assert language == "en"


def test_agent_clarify_message_supports_english() -> None:
    assert ShoppingAgent._clarify_message("en") == "Briefly tell me your budget and what matters most: gaming, camera, or battery life?"
