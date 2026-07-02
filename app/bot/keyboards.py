from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def main_menu(language: str) -> ReplyKeyboardMarkup:
    if language == "uz":
        buttons = [
            [KeyboardButton(text="/phones"), KeyboardButton(text="/compare")],
            [KeyboardButton(text="/help"), KeyboardButton(text="/reset")],
        ]
    else:
        buttons = [
            [KeyboardButton(text="/phones"), KeyboardButton(text="/compare")],
            [KeyboardButton(text="/help"), KeyboardButton(text="/reset")],
        ]
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)
