"""Student timezone change handlers."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from sputnik_offer_crm.bot.keyboards.registration import (
    get_other_timezone_keyboard,
    get_timezone_confirmation_keyboard,
    get_timezone_keyboard,
)
from sputnik_offer_crm.bot.keyboards.student import get_student_menu_keyboard
from sputnik_offer_crm.bot.states import StudentTimezoneChangeStates
from sputnik_offer_crm.db import get_session
from sputnik_offer_crm.services import (
    StudentTimezoneService,
    TimezoneStudentNotFoundError,
)
from sputnik_offer_crm.i18n import t
from sputnik_offer_crm.utils.logging import get_logger
from sputnik_offer_crm.utils.timezone import detect_timezone_from_local_time

router = Router(name="student_timezone_change")
logger = get_logger(__name__)


@router.message(F.text.in_([t("ru", "student.menu.buttons.change_timezone"), t("en", "student.menu.buttons.change_timezone")]))
async def start_timezone_change(message: Message, state: FSMContext) -> None:
    """Start timezone change flow."""
    lang = message.from_user.language_code or "en"
    await state.clear()

    async with get_session() as session:
        service = StudentTimezoneService(session)
        try:
            student, current_timezone = await service.get_student_timezone(
                message.from_user.id
            )

            await message.answer(
                t(lang, "student_timezone.change_prompt", current_timezone=current_timezone),
                reply_markup=get_timezone_keyboard(lang),
            )
            await state.set_state(StudentTimezoneChangeStates.selecting_timezone)

        except TimezoneStudentNotFoundError:
            await message.answer(t(lang, "student_timezone.error_student_not_found"))


@router.callback_query(
    StudentTimezoneChangeStates.selecting_timezone,
    F.data.startswith("tz:"),
)
async def handle_timezone_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle timezone selection."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    timezone_data = callback.data.split(":", 1)[1]

    if timezone_data == "other":
        await callback.message.edit_text(t(lang, "student_timezone.other_timezone_prompt"),
            reply_markup=get_other_timezone_keyboard(lang),
        )
        await state.set_state(StudentTimezoneChangeStates.selecting_other_timezone)
        return

    await state.update_data(selected_timezone=timezone_data)
    await callback.message.edit_text(
        t(lang, "student_timezone.timezone_detected_confirm", detected_timezone=timezone_data),
        reply_markup=get_timezone_confirmation_keyboard(timezone_data, lang),
    )
    await state.set_state(StudentTimezoneChangeStates.confirming_timezone)


@router.callback_query(
    StudentTimezoneChangeStates.selecting_other_timezone,
    F.data.startswith("tz:"),
)
async def handle_other_timezone_selection(
    callback: CallbackQuery, state: FSMContext
) -> None:
    """Handle other timezone selection."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    timezone_data = callback.data.split(":", 1)[1]

    if timezone_data == "back":
        await callback.message.edit_text(t(lang, "student_timezone.select_timezone_again"),
            reply_markup=get_timezone_keyboard(lang),
        )
        await state.set_state(StudentTimezoneChangeStates.selecting_timezone)
        return

    if timezone_data == "input_time":
        await callback.message.edit_text(t(lang, "student_timezone.input_local_time_prompt"))
        await state.set_state(StudentTimezoneChangeStates.waiting_for_local_time)
        return

    await state.update_data(selected_timezone=timezone_data)
    await callback.message.edit_text(
        t(lang, "student_timezone.timezone_detected_confirm", detected_timezone=timezone_data),
        reply_markup=get_timezone_confirmation_keyboard(timezone_data, lang),
    )
    await state.set_state(StudentTimezoneChangeStates.confirming_timezone)


@router.message(StudentTimezoneChangeStates.waiting_for_local_time)
async def handle_local_time_input(message: Message, state: FSMContext) -> None:
    """Handle local time input for timezone detection."""
    lang = message.from_user.language_code or "en"
    local_time = message.text.strip()

    detected_timezone = detect_timezone_from_local_time(local_time)

    if not detected_timezone:
        await message.answer(t(lang, "student_timezone.error_time_format"))
        return

    await state.update_data(selected_timezone=detected_timezone)
    await message.answer(
        t(lang, "student_timezone.timezone_detected_confirm", detected_timezone=detected_timezone),
        reply_markup=get_timezone_confirmation_keyboard(detected_timezone, lang),
    )
    await state.set_state(StudentTimezoneChangeStates.confirming_timezone)


@router.callback_query(
    StudentTimezoneChangeStates.confirming_timezone,
    F.data.startswith("tz_confirm:"),
)
async def handle_timezone_confirmation(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle timezone confirmation and update."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    new_timezone = callback.data.split(":", 1)[1]

    async with get_session() as session:
        service = StudentTimezoneService(session)
        try:
            # Get current timezone first
            student, old_timezone = await service.get_student_timezone(
                callback.from_user.id
            )

            # Check if timezone is the same
            if old_timezone == new_timezone:
                await callback.message.edit_text(t(lang, "student_timezone.already_using_timezone", new_timezone=new_timezone))
                await state.clear()
                await callback.message.answer(
                    t(lang, "student_timezone.main_menu_prompt"),
                    reply_markup=get_student_menu_keyboard(lang),
                )
                return

            # Update timezone
            student, old_tz, new_tz = await service.update_student_timezone(
                callback.from_user.id,
                new_timezone,
            )
            await session.commit()

            await callback.message.edit_text(
                t(lang, "student_timezone.success", old_tz=old_tz, new_tz=new_tz)
            )

            await state.clear()
            await callback.message.answer(
                t(lang, "student_timezone.main_menu_prompt"),
                reply_markup=get_student_menu_keyboard(lang),
            )

        except TimezoneStudentNotFoundError:
            await callback.message.edit_text(t(lang, "student_timezone.error_student_not_found"))
            await state.clear()
        except Exception as e:
            logger.error("Error updating timezone: %s", e)
            await callback.message.edit_text(t(lang, "student_timezone.error_update"))
            await state.clear()


@router.callback_query(
    StudentTimezoneChangeStates.confirming_timezone,
    F.data == "tz:back",
)
async def handle_timezone_reselection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle timezone reselection."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    await callback.message.edit_text(
        t(lang, "student_timezone.select_timezone_again"),
        reply_markup=get_timezone_keyboard(lang),
    )
    await state.set_state(StudentTimezoneChangeStates.selecting_timezone)
