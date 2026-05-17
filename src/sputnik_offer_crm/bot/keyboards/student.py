"""Keyboards for student flow."""

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup
from sputnik_offer_crm.i18n import t


def get_student_menu_keyboard(lang: str) -> ReplyKeyboardMarkup:
    """Get main menu keyboard for student."""
    keyboard = [
        [KeyboardButton(text=t(lang, "student.menu.buttons.progress"))],
        [KeyboardButton(text=t(lang, "student.menu.buttons.deadlines"))],
        [KeyboardButton(text=t(lang, "student.menu.buttons.tasks"))],
        [KeyboardButton(text=t(lang, "student.menu.buttons.send_report"))],
        [KeyboardButton(text=t(lang, "student.menu.buttons.change_timezone"))],
        [KeyboardButton(text=t(lang, "student.menu.buttons.help"))],
    ]
    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
    )


def get_skip_keyboard(lang: str) -> ReplyKeyboardMarkup:
    """Get keyboard with skip button."""
    keyboard = [
        [KeyboardButton(text=t(lang, "student.menu.buttons.skip"))],
    ]
    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
    )
