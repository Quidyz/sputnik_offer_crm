"""Direction and stage management handlers for mentors."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from sputnik_offer_crm.bot.states import DirectionManagementStates
from sputnik_offer_crm.db import get_session
from sputnik_offer_crm.services import (
    DirectionCodeAlreadyExistsError,
    DirectionInUseError,
    DirectionManagementService,
    DirectionNotFoundError,
    DirectionStageInUseError,
    DirectionStageNotFoundError,
    MentorNotFoundError,
    MentorService,
)
from sputnik_offer_crm.i18n import t
from sputnik_offer_crm.utils.logging import get_logger

router = Router(name="direction_management")
logger = get_logger(__name__)


def get_directions_list_keyboard(directions: list, lang: str) -> InlineKeyboardMarkup:
    """Build keyboard for directions list."""
    buttons = []
    for direction in directions:
        status = t(lang, "direction_management.common.active_symbol") if direction.is_active else t(lang, "direction_management.common.inactive_symbol")
        item_text = t(lang, "direction_management.directions.list_item", status=status, name=direction.name)
        buttons.append([
            InlineKeyboardButton(
                text=item_text,
                callback_data=f"dir_view:{direction.id}",
            )
        ])
    buttons.append([
        InlineKeyboardButton(text=t(lang, "direction_management.buttons.add_direction"), callback_data="dir_add")
    ])
    buttons.append([
        InlineKeyboardButton(text=t(lang, "direction_management.buttons.back_to_menu"), callback_data="back_to_menu")
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_direction_actions_keyboard(direction_id: int, is_active: bool, lang: str) -> InlineKeyboardMarkup:
    """Build keyboard for direction actions."""
    buttons = [
        [InlineKeyboardButton(text=t(lang, "direction_management.buttons.stages"), callback_data=f"dir_stages:{direction_id}")],
    ]
    if is_active:
        buttons.append([
            InlineKeyboardButton(
                text=t(lang, "direction_management.buttons.deactivate"),
                callback_data=f"dir_deactivate:{direction_id}",
            )
        ])
    buttons.append([
        InlineKeyboardButton(text=t(lang, "direction_management.buttons.back_to_directions_list"), callback_data="dir_list")
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_stages_list_keyboard(direction_id: int, stages: list, lang: str) -> InlineKeyboardMarkup:
    """Build keyboard for stages list."""
    buttons = []
    for stage in stages:
        status = t(lang, "direction_management.common.active_symbol") if stage.is_active else t(lang, "direction_management.common.inactive_symbol")
        item_text = t(lang, "direction_management.stages.list_item", status=status, number=stage.stage_number, title=stage.title)
        buttons.append([
            InlineKeyboardButton(
                text=item_text,
                callback_data=f"stage_view:{stage.id}",
            )
        ])
    buttons.append([
        InlineKeyboardButton(
            text=t(lang, "direction_management.buttons.add_stage"),
            callback_data=f"stage_add:{direction_id}",
        )
    ])
    buttons.append([
        InlineKeyboardButton(
            text=t(lang, "direction_management.buttons.back_to_direction"),
            callback_data=f"dir_view:{direction_id}",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_stage_actions_keyboard(stage_id: int, direction_id: int, is_active: bool, lang: str) -> InlineKeyboardMarkup:
    """Build keyboard for stage actions."""
    buttons = []
    if is_active:
        buttons.append([
            InlineKeyboardButton(
                text=t(lang, "direction_management.buttons.deactivate"),
                callback_data=f"stage_deactivate:{stage_id}",
            )
        ])
    buttons.append([
        InlineKeyboardButton(
            text=t(lang, "direction_management.buttons.back_to_stages_list"),
            callback_data=f"dir_stages:{direction_id}",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_confirmation_keyboard(action: str, entity_id: int, lang: str) -> InlineKeyboardMarkup:
    """Build confirmation keyboard."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=t(lang, "direction_management.common.yes"), callback_data=f"{action}_confirm:{entity_id}"),
            InlineKeyboardButton(text=t(lang, "direction_management.common.no"), callback_data=f"{action}_cancel:{entity_id}"),
        ]
    ])


@router.message(F.text.in_([t("ru", "mentor.menu.buttons.directional_and_stages"), t("en", "mentor.menu.buttons.directional_and_stages")]))
async def show_directions_list(message: Message, state: FSMContext) -> None:
    """Show list of all directions."""
    lang = message.from_user.language_code or "ru"
    await state.clear()

    async with get_session() as session:
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(message.from_user.id)
        except MentorNotFoundError:
            await message.answer(t(lang, "direction_management.access_denied"))
            return

        service = DirectionManagementService(session)
        directions = await service.list_directions()

        if not directions:
            text = t(lang, "direction_management.directions.list_title") + "\n\n" + t(lang, "direction_management.directions.list_empty")
        else:
            text = t(lang, "direction_management.directions.list_title") + "\n\n" + t(lang, "direction_management.directions.list_prompt")

        await message.answer(text, reply_markup=get_directions_list_keyboard(directions, lang))


@router.callback_query(F.data == "dir_list")
async def callback_show_directions_list(callback: CallbackQuery, state: FSMContext) -> None:
    """Show directions list via callback."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    await state.clear()

    async with get_session() as session:
        service = DirectionManagementService(session)
        directions = await service.list_directions()

        if not directions:
            text = t(lang, "direction_management.directions.list_title") + "\n\n" + t(lang, "direction_management.directions.list_empty")
        else:
            text = t(lang, "direction_management.directions.list_title") + "\n\n" + t(lang, "direction_management.directions.list_prompt")

        await callback.message.edit_text(
            text,
            reply_markup=get_directions_list_keyboard(directions, lang),
        )


@router.callback_query(F.data.startswith("dir_view:"))
async def show_direction_details(callback: CallbackQuery) -> None:
    """Show direction details."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    direction_id = int(callback.data.split(":")[1])

    async with get_session() as session:
        service = DirectionManagementService(session)
        try:
            directions = await service.list_directions()
            direction = next((d for d in directions if d.id == direction_id), None)

            if not direction:
                await callback.message.edit_text(t(lang, "direction_management.directions.deactivate_error_not_found"))
                return

            status_text = t(lang, "direction_management.common.status_active") if direction.is_active else t(lang, "direction_management.common.status_inactive")
            text = t(lang, "direction_management.directions.details_title", name=direction.name) + "\n\n"
            text += t(lang, "direction_management.directions.details_code", code=direction.code) + "\n"
            text += t(lang, "direction_management.directions.details_status", status=status_text)

            await callback.message.edit_text(
                text,
                reply_markup=get_direction_actions_keyboard(direction.id, direction.is_active, lang),
            )
        except Exception as e:
            logger.error("Error showing direction details: %s", e)
            await callback.message.edit_text(t(lang, "direction_management.common.error_loading"))


@router.callback_query(F.data == "dir_add")
async def start_add_direction(callback: CallbackQuery, state: FSMContext) -> None:
    """Start adding new direction."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    await callback.message.edit_text(
        t(lang, "direction_management.directions.add_prompt_code")
    )
    await state.set_state(DirectionManagementStates.entering_direction_code)


@router.message(DirectionManagementStates.entering_direction_code)
async def handle_direction_code_input(message: Message, state: FSMContext) -> None:
    """Handle direction code input."""
    lang = message.from_user.language_code or "ru"
    code = message.text.strip()

    if not code or " " in code:
        await message.answer(t(lang, "direction_management.directions.add_error_code_format"))
        return

    await state.update_data(direction_code=code)
    await message.answer(
        t(lang, "direction_management.directions.add_prompt_name")
    )
    await state.set_state(DirectionManagementStates.entering_direction_name)


@router.message(DirectionManagementStates.entering_direction_name)
async def handle_direction_name_input(message: Message, state: FSMContext) -> None:
    """Handle direction name input."""
    lang = message.from_user.language_code or "ru"
    name = message.text.strip()

    if not name:
        await message.answer(t(lang, "direction_management.directions.add_error_name_empty"))
        return

    data = await state.get_data()
    code = data["direction_code"]

    async with get_session() as session:
        service = DirectionManagementService(session)
        try:
            direction = await service.create_direction(code=code, name=name)
            await session.commit()

            await message.answer(
                t(lang, "direction_management.directions.add_success", code=direction.code, name=direction.name)
            )

            await state.clear()

            directions = await service.list_directions()
            await message.answer(
                t(lang, "direction_management.directions.list_title"),
                reply_markup=get_directions_list_keyboard(directions, lang),
            )

        except DirectionCodeAlreadyExistsError as e:
            await message.answer(t(lang, "direction_management.directions.add_error_code_exists", error_message=str(e)))
            await state.set_state(DirectionManagementStates.entering_direction_code)
        except Exception as e:
            logger.error("Error creating direction: %s", e)
            await message.answer(t(lang, "direction_management.directions.add_error_generic"))
            await state.clear()


@router.callback_query(F.data.startswith("dir_deactivate:"))
async def confirm_deactivate_direction(callback: CallbackQuery) -> None:
    """Ask confirmation for direction deactivation."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    direction_id = int(callback.data.split(":")[1])

    await callback.message.edit_text(
        t(lang, "direction_management.directions.deactivate_confirm_title") + "\n\n" +
        t(lang, "direction_management.directions.deactivate_confirm_message"),
        reply_markup=get_confirmation_keyboard("dir_deactivate", direction_id, lang),
    )


@router.callback_query(F.data.startswith("dir_deactivate_confirm:"))
async def handle_deactivate_direction(callback: CallbackQuery) -> None:
    """Handle direction deactivation."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    direction_id = int(callback.data.split(":")[1])

    async with get_session() as session:
        service = DirectionManagementService(session)
        try:
            direction = await service.deactivate_direction(direction_id)
            await session.commit()

            await callback.message.edit_text(
                t(lang, "direction_management.directions.deactivate_success", name=direction.name)
            )

            directions = await service.list_directions()
            await callback.message.answer(
                t(lang, "direction_management.directions.list_title"),
                reply_markup=get_directions_list_keyboard(directions, lang),
            )

        except DirectionNotFoundError:
            await callback.message.edit_text(t(lang, "direction_management.directions.deactivate_error_not_found"))
        except DirectionInUseError as e:
            await callback.message.edit_text(t(lang, "direction_management.directions.deactivate_error_in_use", error_message=str(e)))
        except Exception as e:
            logger.error("Error deactivating direction: %s", e)
            await callback.message.edit_text(t(lang, "direction_management.directions.deactivate_error_generic"))


@router.callback_query(F.data.startswith("dir_deactivate_cancel:"))
async def cancel_deactivate_direction(callback: CallbackQuery) -> None:
    """Cancel direction deactivation."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    direction_id = int(callback.data.split(":")[1])

    async with get_session() as session:
        service = DirectionManagementService(session)
        directions = await service.list_directions()
        direction = next((d for d in directions if d.id == direction_id), None)

        if direction:
            status_text = t(lang, "direction_management.common.status_active") if direction.is_active else t(lang, "direction_management.common.status_inactive")
            text = t(lang, "direction_management.directions.details_title", name=direction.name) + "\n\n"
            text += t(lang, "direction_management.directions.details_code", code=direction.code) + "\n"
            text += t(lang, "direction_management.directions.details_status", status=status_text)
            await callback.message.edit_text(
                text,
                reply_markup=get_direction_actions_keyboard(direction.id, direction.is_active, lang),
            )


@router.callback_query(F.data.startswith("dir_stages:"))
async def show_direction_stages(callback: CallbackQuery) -> None:
    """Show stages for direction."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    direction_id = int(callback.data.split(":")[1])

    async with get_session() as session:
        service = DirectionManagementService(session)
        try:
            directions = await service.list_directions()
            direction = next((d for d in directions if d.id == direction_id), None)

            if not direction:
                await callback.message.edit_text(t(lang, "direction_management.directions.deactivate_error_not_found"))
                return

            stages = await service.get_direction_stages(direction_id)

            if not stages:
                text = t(lang, "direction_management.stages.list_title", direction_name=direction.name) + "\n\n" + t(lang, "direction_management.stages.list_empty")
            else:
                text = t(lang, "direction_management.stages.list_title", direction_name=direction.name) + "\n\n" + t(lang, "direction_management.stages.list_prompt")

            await callback.message.edit_text(
                text,
                reply_markup=get_stages_list_keyboard(direction_id, stages, lang),
            )

        except DirectionNotFoundError:
            await callback.message.edit_text(t(lang, "direction_management.directions.deactivate_error_not_found"))
        except Exception as e:
            logger.error("Error showing stages: %s", e)
            await callback.message.edit_text(t(lang, "direction_management.common.error_loading"))


@router.callback_query(F.data.startswith("stage_view:"))
async def show_stage_details(callback: CallbackQuery) -> None:
    """Show stage details."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    stage_id = int(callback.data.split(":")[1])

    async with get_session() as session:
        service = DirectionManagementService(session)
        try:
            from sputnik_offer_crm.models import Stage
            from sqlalchemy import select

            result = await session.execute(select(Stage).where(Stage.id == stage_id))
            stage = result.scalar_one_or_none()

            if not stage:
                await callback.message.edit_text(t(lang, "direction_management.stages.deactivate_error_not_found"))
                return

            status_text = t(lang, "direction_management.common.status_active") if stage.is_active else t(lang, "direction_management.common.status_inactive")
            text = t(lang, "direction_management.stages.details_title", stage_number=stage.stage_number, title=stage.title) + "\n\n"
            text += t(lang, "direction_management.stages.details_status", status=status_text) + "\n"

            if stage.description:
                text += t(lang, "direction_management.stages.details_description", description=stage.description) + "\n"

            if stage.planned_duration_days:
                text += t(lang, "direction_management.stages.details_planned_duration", duration=stage.planned_duration_days) + "\n"

            await callback.message.edit_text(
                text,
                reply_markup=get_stage_actions_keyboard( # Pass lang here
                    stage.id,
                    stage.direction_id,
                    stage.is_active,
                    lang,
                ),
            )

        except Exception as e:
            logger.error("Error showing stage details: %s", e)
            await callback.message.edit_text(t(lang, "direction_management.common.error_loading"))


@router.callback_query(F.data.startswith("stage_add:"))
async def start_add_stage(callback: CallbackQuery, state: FSMContext) -> None:
    """Start adding new stage."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    direction_id = int(callback.data.split(":")[1])

    await state.update_data(stage_direction_id=direction_id)
    await callback.message.edit_text(
        t(lang, "direction_management.stages.add_prompt_title")
    )
    await state.set_state(DirectionManagementStates.entering_stage_title)


@router.message(DirectionManagementStates.entering_stage_title)
async def handle_stage_title_input(message: Message, state: FSMContext) -> None:
    """Handle stage title input."""
    lang = message.from_user.language_code or "ru"
    title = message.text.strip()

    if not title:
        await message.answer(t(lang, "direction_management.stages.add_error_title_empty"))
        return

    await state.update_data(stage_title=title)
    await message.answer(
        t(lang, "direction_management.stages.add_prompt_description")
    )
    await state.set_state(DirectionManagementStates.entering_stage_description)


@router.message(DirectionManagementStates.entering_stage_description)
async def handle_stage_description_input(message: Message, state: FSMContext) -> None:
    """Handle stage description input."""
    lang = message.from_user.language_code or "ru"
    description = message.text.strip()

    if description == "-":
        description = None

    await state.update_data(stage_description=description)
    await message.answer(
        t(lang, "direction_management.stages.add_prompt_duration")
    )
    await state.set_state(DirectionManagementStates.entering_stage_duration)


@router.message(DirectionManagementStates.entering_stage_duration)
async def handle_stage_duration_input(message: Message, state: FSMContext) -> None:
    """Handle stage duration input."""
    lang = message.from_user.language_code or "ru"
    duration_text = message.text.strip()

    duration = None
    if duration_text != "-":
        try:
            duration = int(duration_text)
            if duration <= 0:
                await message.answer(
                    t(lang, "direction_management.stages.add_error_duration_positive")
                )
                return
        except ValueError:
            await message.answer(
                t(lang, "direction_management.stages.add_error_duration_format")
            )
            return

    data = await state.get_data()
    direction_id = data["stage_direction_id"]
    title = data["stage_title"]
    description = data.get("stage_description")

    async with get_session() as session:
        service = DirectionManagementService(session)
        try:
            stage = await service.create_stage(
                direction_id=direction_id,
                title=title,
                description=description,
                planned_duration_days=duration,
            )
            await session.commit()

            await message.answer(
                t(lang, "direction_management.stages.add_success", stage_number=stage.stage_number, title=stage.title)
            )

            await state.clear()

            stages = await service.get_direction_stages(direction_id)
            directions = await service.list_directions()
            direction = next((d for d in directions if d.id == direction_id), None)

            if direction:
                text = t(lang, "direction_management.stages.list_title", direction_name=direction.name)
                await message.answer(
                    text,
                    reply_markup=get_stages_list_keyboard(direction_id, stages, lang),
                )

        except DirectionNotFoundError:
            await message.answer(t(lang, "direction_management.stages.add_error_direction_not_found"))
            await state.clear()
        except Exception as e:
            logger.error("Error creating stage: %s", e)
            await message.answer(t(lang, "direction_management.stages.add_error_generic"))
            await state.clear()


@router.callback_query(F.data.startswith("stage_deactivate:"))
async def confirm_deactivate_stage(callback: CallbackQuery) -> None:
    """Ask confirmation for stage deactivation."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    stage_id = int(callback.data.split(":")[1])

    await callback.message.edit_text(
        t(lang, "direction_management.stages.deactivate_confirm_title") + "\n\n" +
        t(lang, "direction_management.stages.deactivate_confirm_message"),
        reply_markup=get_confirmation_keyboard("stage_deactivate", stage_id, lang),
    )


@router.callback_query(F.data.startswith("stage_deactivate_confirm:"))
async def handle_deactivate_stage(callback: CallbackQuery) -> None:
    """Handle stage deactivation."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    stage_id = int(callback.data.split(":")[1])

    async with get_session() as session:
        service = DirectionManagementService(session)
        try:
            stage = await service.deactivate_stage(stage_id)
            await session.commit()

            await callback.message.edit_text(
                t(lang, "direction_management.stages.deactivate_success", title=stage.title)
            )

            stages = await service.get_direction_stages(stage.direction_id)
            directions = await service.list_directions()
            direction = next((d for d in directions if d.id == stage.direction_id), None)

            if direction:
                text = t(lang, "direction_management.stages.list_title", direction_name=direction.name)
                await callback.message.answer(
                    text,
                    reply_markup=get_stages_list_keyboard(stage.direction_id, stages, lang),
                )

        except DirectionStageNotFoundError:
            await callback.message.edit_text(t(lang, "direction_management.stages.deactivate_error_not_found"))
        except DirectionStageInUseError as e:
            await callback.message.edit_text(t(lang, "direction_management.stages.deactivate_error_in_use", error_message=str(e)))
        except Exception as e:
            logger.error("Error deactivating stage: %s", e)
            await callback.message.edit_text(t(lang, "direction_management.stages.deactivate_error_generic"))


@router.callback_query(F.data.startswith("stage_deactivate_cancel:"))
async def cancel_deactivate_stage(callback: CallbackQuery) -> None:
    """Cancel stage deactivation."""
    lang = callback.from_user.language_code or "ru"
    await callback.answer()
    stage_id = int(callback.data.split(":")[1])

    async with get_session() as session:
        try:
            from sputnik_offer_crm.models import Stage
            from sqlalchemy import select

            result = await session.execute(select(Stage).where(Stage.id == stage_id))
            stage = result.scalar_one_or_none()

            if stage:
                status_text = t(lang, "direction_management.common.status_active") if stage.is_active else t(lang, "direction_management.common.status_inactive")
                text = t(lang, "direction_management.stages.details_title", stage_number=stage.stage_number, title=stage.title) + "\n\n"
                text += t(lang, "direction_management.stages.details_status", status=status_text) + "\n"

                if stage.description:
                    text += t(lang, "direction_management.stages.details_description", description=stage.description) + "\n"

                if stage.planned_duration_days:
                    text += t(lang, "direction_management.stages.details_planned_duration", duration=stage.planned_duration_days) + "\n"

                await callback.message.edit_text(
                    text,
                    reply_markup=get_stage_actions_keyboard( # Pass lang here
                        stage.id,
                        stage.direction_id,
                        stage.is_active,
                        lang,
                    ),
                )

        except Exception as e:
            logger.error("Error canceling stage deactivation: %s", e)
            await callback.message.edit_text(t(lang, "direction_management.common.error_generic"))
