import logging
from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import Message

from app.agent.shopping_agent import ShoppingAgent
from app.agent.tool_router import ToolRouter
from app.bot.keyboards import main_menu
from app.db.repositories.message_repository import MessageRepository
from app.db.repositories.phone_repository import PhoneRepository
from app.db.repositories.user_repository import UserRepository
from app.db.session import async_session_factory
from app.i18n import tr
from app.llm.gemini_client import GeminiClient
from app.services.memory_service import MemoryService
from app.services.phone_service import PhoneService
from app.tools.phone_tools import PhoneTools

logger = logging.getLogger(__name__)

router = Router()


@router.message(CommandStart())
async def start_command(message: Message) -> None:
    async with async_session_factory() as session:
        memory_service = _build_memory_service(session)
        language = await _resolve_message_language(
            session=session,
            telegram_id=message.from_user.id,
            telegram_language=message.from_user.language_code if message.from_user else None,
            text=message.text or "",
        )
        await memory_service.ensure_user(
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            language=language,
        )
        await session.commit()

    text = tr(language, "start_greeting")
    await message.answer(text, reply_markup=main_menu(language))


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    async with async_session_factory() as session:
        language = await _resolve_message_language(
            session=session,
            telegram_id=message.from_user.id,
            telegram_language=message.from_user.language_code if message.from_user else None,
            text=message.text or "",
        )
    text = tr(language, "help_text")
    await message.answer(text, reply_markup=main_menu(language))


@router.message(Command("reset"))
async def reset_command(message: Message) -> None:
    async with async_session_factory() as session:
        memory_service = _build_memory_service(session)
        language = await _resolve_message_language(
            session=session,
            telegram_id=message.from_user.id,
            telegram_language=message.from_user.language_code if message.from_user else None,
            text=message.text or "",
        )
        await memory_service.ensure_user(
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            language=language,
        )
        await memory_service.reset_user_context(telegram_id=message.from_user.id)
        await session.commit()

    text = tr(language, "reset_done")
    await message.answer(text, reply_markup=main_menu(language))


@router.message(Command("phones"))
async def phones_command(message: Message) -> None:
    async with async_session_factory() as session:
        language = await _resolve_message_language(
            session=session,
            telegram_id=message.from_user.id,
            telegram_language=message.from_user.language_code if message.from_user else None,
            text=message.text or "",
        )
        phone_service = _build_phone_service(session)
        phones = await phone_service.list_available(limit=10)

    if not phones:
        text = tr(language, "no_phones")
        await message.answer(text, reply_markup=main_menu(language))
        return

    header = tr(language, "phones_header")
    lines = [header]
    for phone in phones[:8]:
        lines.append(f"- {phone['brand']} {phone['model']} — {phone['price']:,} сум")
    await message.answer("\n".join(lines), reply_markup=main_menu(language))


@router.message(Command("compare"))
async def compare_command(message: Message, command: CommandObject) -> None:
    args = (command.args or "").strip()
    async with async_session_factory() as session:
        language = await _resolve_message_language(
            session=session,
            telegram_id=message.from_user.id,
            telegram_language=message.from_user.language_code if message.from_user else None,
            text=message.text or "",
        )
    if not args:
        text = tr(language, "compare_prompt")
        await message.answer(text, reply_markup=main_menu(language))
        return
    prompt = tr(language, "compare_command_prefix", args=args)
    await _process_agent_message(message, prompt, language)


@router.message(F.text)
async def text_message(message: Message) -> None:
    async with async_session_factory() as session:
        language = await _resolve_message_language(
            session=session,
            telegram_id=message.from_user.id,
            telegram_language=message.from_user.language_code if message.from_user else None,
            text=message.text or "",
        )
    await _process_agent_message(message, message.text or "", language)


@router.message()
async def fallback_message(message: Message) -> None:
    language = _resolve_language(
        telegram_language=message.from_user.language_code if message.from_user else None,
        text=message.caption or "",
    )
    text = tr(language, "text_only")
    await message.answer(text, reply_markup=main_menu(language))


async def _process_agent_message(message: Message, user_text: str, language: str) -> None:
    try:
        async with async_session_factory() as session:
            memory_service = _build_memory_service(session)
            phone_service = _build_phone_service(session)

            user = await memory_service.ensure_user(
                telegram_id=message.from_user.id,
                username=message.from_user.username,
                first_name=message.from_user.first_name,
                language=language,
            )
            await memory_service.save_message(user_id=user.id, role="user", content=user_text)
            recent_messages = await memory_service.get_recent_messages(user_id=user.id, limit=10)

            agent = ShoppingAgent(
                gemini_client=GeminiClient(),
                tool_router=ToolRouter(
                    phone_tools=PhoneTools(phone_service),
                ),
            )
            result = await agent.run(
                telegram_id=message.from_user.id,
                user_message=user_text,
                language=language,
                recent_messages=recent_messages,
            )
            await memory_service.save_message(user_id=user.id, role="assistant", content=result.message)
            await session.commit()
    except Exception:
        logger.exception("Failed to process Telegram message")
        error_text = tr(language, "generic_error")
        await message.answer(error_text, reply_markup=main_menu(language))
        return

    await message.answer(result.message, reply_markup=main_menu(language))


def _build_memory_service(session) -> MemoryService:
    return MemoryService(
        user_repository=UserRepository(session),
        message_repository=MessageRepository(session),
    )


def _build_phone_service(session) -> PhoneService:
    return PhoneService(repository=PhoneRepository(session))


async def _resolve_message_language(
    *,
    session,
    telegram_id: int,
    telegram_language: str | None,
    text: str,
) -> str:
    detected = _resolve_language(telegram_language=telegram_language, text=text)
    if text and detected in {"uz", "en"}:
        return detected
    if text and _contains_cyrillic(text):
        return "ru"
    user = await UserRepository(session).get_by_telegram_id(telegram_id)
    if user and user.language in {"uz", "ru", "en"}:
        return user.language
    return detected


def _resolve_language(telegram_language: str | None, text: str) -> str:
    uzbek_markers = (
        " men ",
        " kerak ",
        " qidir",
        " uchun ",
        " telefon ",
        " narx",
        " talaba",
        " smartfon",
        " maslahat",
        " budjet",
        " budjetim",
        " so'm",
        " som",
        " qanasa",
        " qanaqa",
        " mumkin",
        " assalomu",
        " nimaga ",
        " nima ",
        " nega ",
        " qanday ",
        " qayer ",
        " qachon ",
        " osmon ",
        " bulut ",
        " rang",
        " ko'k",
        " kok",
        " bilan ",
        " haqida ",
    )
    normalized = f" {text.lower()} "
    if any(marker in normalized for marker in uzbek_markers) or _looks_like_uzbek_latin(text):
        return "uz"
    if _contains_cyrillic(text):
        return "ru"
    if _looks_like_english(text):
        return "en"
    if telegram_language and telegram_language.lower().startswith("en"):
        return "en"
    if telegram_language and telegram_language.lower().startswith("uz"):
        return "uz"
    return "ru"


def _contains_cyrillic(text: str) -> bool:
    return any("а" <= char.lower() <= "я" or char.lower() in {"ё", "ў", "қ", "ғ", "ҳ"} for char in text)


def _looks_like_uzbek_latin(text: str) -> bool:
    normalized = (
        text.lower()
        .replace("’", "'")
        .replace("‘", "'")
        .replace("`", "'")
        .replace("ʼ", "'")
        .replace("ʻ", "'")
    )
    if any(marker in normalized for marker in ("o'", "g'", "oʻ", "gʻ", "sh ", " ch ", " ng ")):
        return True
    uzbek_words = ("men", "menga", "nega", "nimaga", "qanday", "qanaqa", "qayer", "uchun", "bilan", "haqida")
    tokens = normalized.replace("?", " ").replace("!", " ").replace(".", " ").split()
    return sum(token in uzbek_words for token in tokens) >= 1


def _looks_like_english(text: str) -> bool:
    normalized = text.lower()
    if _contains_cyrillic(text):
        return False
    english_words = (
        " the ", " what ", " which ", " phone ", " smartphone ", " cheapest ", " expensive ", " budget ",
        " camera ", " battery ", " compare ", " tell me ", " under ", " with ", " for ", " i need ", " can you ",
    )
    padded = f" {normalized} "
    if any(marker in padded for marker in english_words):
        return True
    return any("a" <= char.lower() <= "z" for char in text)
