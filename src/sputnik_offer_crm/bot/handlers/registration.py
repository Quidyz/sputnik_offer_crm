"""Registration handlers."""

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from sputnik_offer_crm.bot.keyboards import (
    get_other_timezone_keyboard,
    get_timezone_confirmation_keyboard,
    get_timezone_keyboard,
)
from sputnik_offer_crm.bot.states import RegistrationStates
from sputnik_offer_crm.db import get_session
from sputnik_offer_crm.services import (
    DirectionHasNoStagesError,
    EventNotificationService,
    InviteCodeAlreadyUsedError,
    InviteCodeNotFoundError,
    RegistrationService,
)
from sputnik_offer_crm.i18n import t
from sputnik_offer_crm.utils.logging import get_logger
from sputnik_offer_crm.utils.timezone import detect_timezone_from_local_time

router = Router(name="registration")
logger = get_logger(__name__)


async def show_student_menu(message: Message) -> None:
    """Show main menu for registered student."""
    from sputnik_offer_crm.bot.handlers.student import show_student_menu as _show_student_menu
    await _show_student_menu(message)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, command: CommandObject) -> None:
    """Handle /start command with role-based routing."""
    lang = message.from_user.language_code or "eu"
    async with get_session() as session:
        from sputnik_offer_crm.services import MentorService

        # Check if user is a mentor
        mentor_service = MentorService(session)
        mentor = await mentor_service.get_mentor(message.from_user.id)

        if mentor and mentor.is_active:
            # User is a mentor - show mentor menu
            from sputnik_offer_crm.bot.handlers.mentor import show_mentor_menu
            await show_mentor_menu(message)
            await state.clear()
            return

        # Check if user is a student
        student_service = RegistrationService(session)
        existing_student = await student_service.check_student_exists(message.from_user.id)

        if existing_student:
            # User is a student - show student menu
            await show_student_menu(message)
            await state.clear()
            return

    # User is a guest - start registration flow
    if command.args:
        invite_code = command.args.strip()
        await process_invite_code(message, state, invite_code)
    else:
        await message.answer(t(lang, "registration.welcome_prompt"))
        await state.set_state(RegistrationStates.waiting_for_code)


@router.message(RegistrationStates.waiting_for_code)
async def handle_invite_code_input(message: Message, state: FSMContext) -> None:
    """Handle invite code input."""
    lang = message.from_user.language_code or "eu"
    invite_code = message.text.strip()
    await process_invite_code(message, state, invite_code)


async def process_invite_code(
    message: Message, state: FSMContext, invite_code: str
) -> None:
    """Process and validate invite code."""
    lang = message.from_user.language_code or "eu"
    async with get_session() as session:
        service = RegistrationService(session)

        try:
            validated_code = await service.validate_invite_code(invite_code)
        except InviteCodeNotFoundError:
            await message.answer(t(lang, "registration.error_code_not_found"))
            return
        except InviteCodeAlreadyUsedError:
            await message.answer(t(lang, "registration.error_code_used"))
            return

        # Store invite code string in FSM data
        await state.update_data(invite_code_str=invite_code)

        # Ask for timezone
        await message.answer(
            t(lang, "registration.code_accepted_prompt_timezone"),
            reply_markup=get_timezone_keyboard(lang),
        )
        await state.set_state(RegistrationStates.waiting_for_timezone)


@router.callback_query(
    RegistrationStates.waiting_for_timezone, F.data.startswith("tz:")
)
async def handle_timezone_selection(
    callback: CallbackQuery, state: FSMContext
) -> None:
    """Handle timezone selection."""
    lang = callback.from_user.language_code or "eu"
    await callback.answer()

    timezone_data = callback.data.split(":", 1)[1]

    if timezone_data == "other":
        await callback.message.edit_text(t(lang, "registration.other_timezone_prompt"),
            reply_markup=get_other_timezone_keyboard(lang),
        )
        return

    if timezone_data == "back":
        await callback.message.edit_text(t(lang, "registration.select_timezone_again"),
            reply_markup=get_timezone_keyboard(lang),
        )
        return

    if timezone_data == "input_time":
        await callback.message.edit_text(t(lang, "registration.input_local_time_prompt"))
        await state.set_state(RegistrationStates.waiting_for_local_time)
        return

    # Direct timezone selection - complete registration
    await complete_registration(callback, state, timezone_data)


@router.message(RegistrationStates.waiting_for_local_time)
async def handle_local_time_input(message: Message, state: FSMContext) -> None:
    """Handle local time input for timezone detection."""
    lang = message.from_user.language_code or "eu"
    local_time_str = message.text.strip()

    # Detect timezone from local time
    detection_result = detect_timezone_from_local_time(local_time_str)

    if not detection_result:
        await message.answer(t(lang, "registration.error_time_format"))
        return

    # Store detected timezone and ask for confirmation
    await state.update_data(detected_timezone=detection_result.timezone_str)

    await message.answer(
        t(lang, "registration.timezone_detected_confirm", display_name=detection_result.display_name),
        reply_markup=get_timezone_confirmation_keyboard(detection_result.timezone_str, lang),
    )
    await state.set_state(RegistrationStates.confirming_timezone)


@router.callback_query(
    RegistrationStates.confirming_timezone, F.data.startswith("tz_confirm:")
)
async def handle_timezone_confirmation(
    callback: CallbackQuery, state: FSMContext
) -> None:
    """Handle timezone confirmation."""
    await callback.answer()

    timezone_str = callback.data.split(":", 1)[1]

    # Complete registration with confirmed timezone
    await complete_registration(callback, state, timezone_str)


@router.callback_query(
    RegistrationStates.confirming_timezone, F.data == "tz:back"
)
async def handle_timezone_reselection(
    callback: CallbackQuery, state: FSMContext
) -> None:
    """Handle timezone reselection from confirmation."""
    lang = callback.from_user.language_code or "eu"
    await callback.answer()

    await callback.message.edit_text(t(lang, "registration.select_timezone_again"),
        reply_markup=get_timezone_keyboard(lang),
    )
    await state.set_state(RegistrationStates.waiting_for_timezone)


async def complete_registration(
    callback: CallbackQuery, state: FSMContext, timezone_str: str
) -> None:
    """Complete student registration."""
    lang = callback.from_user.language_code or "eu"
    data = await state.get_data()
    invite_code_str = data.get("invite_code_str")

    if not invite_code_str:
        await callback.message.edit_text(t(lang, "registration.error_no_invite_code_in_state"))
        await state.clear()
        return

    async with get_session() as session:
        service = RegistrationService(session)

        try:
            registration_result = await service.complete_registration(
                telegram_id=callback.from_user.id,
                first_name=callback.from_user.first_name,
                last_name=callback.from_user.last_name,
                username=callback.from_user.username,
                timezone_str=timezone_str,
                invite_code_str=invite_code_str,
            )

            await callback.message.edit_text(
                t(
                    lang, 
                    "registration.success",
                    direction_name=registration_result.direction.name,
                    first_stage_title=registration_result.first_stage.title,
                    timezone_str=timezone_str
                )
            )

            logger.info(
                "Student registered",
                student_id=registration_result.student.id,
                telegram_id=callback.from_user.id,
                direction_id=registration_result.direction.id,
            )

            # Send welcome notification
            notification_service = EventNotificationService()
            await notification_service.notify_registration_complete(
                student=registration_result.student,
                direction_name=registration_result.direction.name,
                first_stage_title=registration_result.first_stage.title,
            )

        except InviteCodeNotFoundError:
            await callback.message.edit_text(t(lang, "registration.error_no_invite_code_in_state"))
        except InviteCodeAlreadyUsedError:
            await callback.message.edit_text(t(lang, "registration.error_code_used"))
        except DirectionHasNoStagesError as e:
            logger.error("Direction has no stages", error=str(e))
            await callback.message.edit_text(t(lang, "registration.error_direction_config"))
        except Exception as e:
            logger.error("Registration failed", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "registration.error_generic"))
        finally:
            await state.clear()
