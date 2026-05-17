"""Mentor handlers."""

from datetime import date

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton, InlineKeyboardMarkup

from sputnik_offer_crm.bot.keyboards import (
    get_direction_selection_keyboard,
    get_mentor_menu_keyboard,
    get_timezone_keyboard,
)
from sputnik_offer_crm.bot.keyboards.mentor import get_mentor_timezone_fallback_keyboard
from sputnik_offer_crm.bot.states import MentorInviteCodeStates, MentorStudentViewStates, MentorTaskCreationStates
from sputnik_offer_crm.db import get_session
from sputnik_offer_crm.services import (
    AlreadyOnFinalStageError,
    AlreadyOnThisStageError,
    DeadlineManagementError,
    DeadlineStudentHasNoProgressError,
    DeadlineStudentNotFoundError,
    EventNotificationService,
    InviteCodeGenerationError,
    InvalidDeadlineDateError,
    ManualStageSelectionError,
    MentorDeadlineService,
    MentorAdminRequiredError,
    MentorNotFoundError,
    MentorOfferCompletionService,
    MentorPauseResumeService,
    MentorProgressService,
    MentorService,
    MentorStudentService,
    MentorStudentStatusService,
    MoveToNextStageError,
    NoStagesFoundError,
    OfferCompletionError,
    OfferCompletionStudentNotFoundError,
    PauseResumeError,
    PauseResumeStudentInactiveError,
    PauseResumeStudentNotFoundError,
    StageNotFoundError,
    StageNotInDirectionError,
    StatusStudentNotFoundError,
    StudentAlreadyCompletedError,
    StudentAlreadyInactiveError,
    StudentAlreadyPausedError,
    StudentHasNoProgressError,
    StudentInactiveError,
    StudentNotFoundError as ProgressStudentNotFoundError,
    StudentNotPausedError,
    StudentStatusManagementError,
)
from sputnik_offer_crm.utils.logging import get_logger
from sputnik_offer_crm.i18n import t

router = Router(name="mentor")
logger = get_logger(__name__)


async def show_mentor_menu(message: Message) -> None:
    """Show main menu for mentor."""
    lang = message.from_user.language_code or "en"
    
    await message.answer(
        f"{t(lang, 'mentor.menu.title')}\n\n"
        f"{t(lang, 'mentor.menu.description')}",
        reply_markup=get_mentor_menu_keyboard(lang),
    )


@router.message(Command("make_mentor"))
async def make_mentor(message: Message) -> None:
    """Promote existing known user to mentor by telegram_id."""
    lang = message.from_user.language_code or "en"
    
    if not message.text:
        await message.answer(t(lang, "mentor.make_mentor.usage"))
        return

    parts = message.text.strip().split(maxsplit=1)
    if len(parts) != 2:
        await message.answer(t(lang, "mentor.make_mentor.usage"))
        return

    try:
        target_telegram_id = int(parts[1].strip())
        if target_telegram_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer(t(lang, "mentor.make_mentor.invalid_id"))
        return

    async with get_session() as session:
        mentor_service = MentorService(session)
        try:
            actor = await mentor_service.check_mentor_admin_access(message.from_user.id)
        except (MentorNotFoundError, MentorAdminRequiredError):
            await message.answer(t(lang, "mentor.make_mentor.access_denied"))
            return

        from sqlalchemy import select
        from sputnik_offer_crm.models import Mentor, Student

        student_result = await session.execute(
            select(Student).where(Student.telegram_id == target_telegram_id)
        )
        student = student_result.scalar_one_or_none()
        if not student:
            await message.answer(t(lang, "mentor.make_mentor.user_not_found"))
            return

        mentor_result = await session.execute(
            select(Mentor).where(Mentor.telegram_id == target_telegram_id)
        )
        mentor = mentor_result.scalar_one_or_none()

        if mentor:
            if not mentor.is_active:
                mentor.is_active = True
                await session.commit()
                action = "reactivated"
            else:
                action = "already_active"
        else:
            mentor = Mentor(
                telegram_id=student.telegram_id,
                first_name=student.first_name,
                last_name=student.last_name,
                username=student.username,
                is_active=True,
            )
            session.add(mentor)
            await session.commit()
            action = "created"

        logger.info(
            "Mentor promotion executed",
            actor_mentor_id=actor.id,
            actor_telegram_id=actor.telegram_id,
            target_telegram_id=target_telegram_id,
            target_student_id=student.id,
            action=action,
        )

        await message.answer(t(lang, "mentor.make_mentor.success", target_telegram_id=target_telegram_id))


@router.message(Command("revoke_mentor"))
async def revoke_mentor(message: Message) -> None:
    """Revoke mentor access by telegram_id (soft deactivation)."""
    lang = message.from_user.language_code or "en"
    
    if not message.text:
        await message.answer(t(lang, "mentor.revoke_mentor.usage"))
        return

    parts = message.text.strip().split(maxsplit=1)
    if len(parts) != 2:
        await message.answer(t(lang, "mentor.revoke_mentor.usage"))
        return

    try:
        target_telegram_id = int(parts[1].strip())
        if target_telegram_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer(t(lang, "mentor.revoke_mentor.invalid_id"))
        return

    async with get_session() as session:
        mentor_service = MentorService(session)
        try:
            actor = await mentor_service.check_mentor_admin_access(message.from_user.id)
        except (MentorNotFoundError, MentorAdminRequiredError):
            await message.answer(t(lang, "mentor.revoke_mentor.access_denied"))
            return

        from sqlalchemy import select
        from sputnik_offer_crm.models import Mentor

        mentor_result = await session.execute(
            select(Mentor).where(Mentor.telegram_id == target_telegram_id)
        )
        target = mentor_result.scalar_one_or_none()
        if not target:
            await message.answer(t(lang, "mentor.revoke_mentor.user_not_found"))
            return

        if target.is_active:
            target.is_active = False
            await session.commit()
            action = "revoked"
        else:
            action = "already_revoked"

        logger.info(
            "Mentor revoke executed",
            actor_mentor_id=actor.id,
            actor_telegram_id=actor.telegram_id,
            target_telegram_id=target_telegram_id,
            target_mentor_id=target.id,
            action=action,
        )

        await message.answer(
            t(lang, "mentor.revoke_mentor.success", target_telegram_id=target_telegram_id)
        )


@router.message(Command("list_mentors"))
async def list_mentors(message: Message) -> None:
    """List mentors (ops read-only)."""
    lang = message.from_user.language_code or "en"
    async with get_session() as session:
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(message.from_user.id)
        except MentorNotFoundError:
            await message.answer(t(lang, "mentor.list_mentors.access_denied"))
            return

        from sqlalchemy import desc, select
        from sputnik_offer_crm.models import Mentor

        result = await session.execute(
            select(Mentor).order_by(desc(Mentor.is_active), Mentor.id.asc())
        )
        mentors = result.scalars().all()

        if not mentors:
            await message.answer(t(lang, "mentor.list_mentors.empty"))
            return

        lines = [t(lang, "mentor.list_mentors.title")]
        for idx, mentor in enumerate(mentors, 1):
            status = t(lang, "mentor.list_mentors.status_active") if mentor.is_active else t(lang, "mentor.list_mentors.status_inactive")
            full_name = mentor.first_name + (f" {mentor.last_name}" if mentor.last_name else "")
            username = f"@{mentor.username}" if mentor.username else "—"
            lines.append(
                t(lang, "mentor.list_mentors.item", idx=idx, full_name=full_name, telegram_id=mentor.telegram_id, username=username, status=status)
            )

        await message.answer("\n".join(lines))


@router.message(Command("make_mentor_admin"))
async def make_mentor_admin(message: Message) -> None:
    """Grant mentor admin role to existing mentor by telegram_id."""
    lang = message.from_user.language_code or "en"
        
    if not message.text:
        await message.answer(t(lang, "mentor.make_mentor_admin.usage"))
        return

    parts = message.text.strip().split(maxsplit=1)
    if len(parts) != 2:
        await message.answer(t(lang, "mentor.make_mentor_admin.usage"))
        return

    try:
        target_telegram_id = int(parts[1].strip())
        if target_telegram_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer(t(lang, "mentor.make_mentor_admin.invalid_id"))
        return

    async with get_session() as session:
        mentor_service = MentorService(session)
        try:
            actor = await mentor_service.check_mentor_admin_access(message.from_user.id)
        except (MentorNotFoundError, MentorAdminRequiredError):
            await message.answer(t(lang, "mentor.make_mentor_admin.access_denied"))
            return

        from sqlalchemy import select
        from sputnik_offer_crm.models import Mentor

        result = await session.execute(
            select(Mentor).where(Mentor.telegram_id == target_telegram_id)
        )
        target = result.scalar_one_or_none()
        if not target:
            await message.answer(t(lang, "mentor.make_mentor_admin.user_not_found"))
            return

        if target.is_admin:
            action = "already_admin"
        else:
            target.is_admin = True
            await session.commit()
            action = "promoted_admin"

        logger.info(
            "Mentor admin promotion executed",
            actor_mentor_id=actor.id,
            actor_telegram_id=actor.telegram_id,
            target_mentor_id=target.id,
            target_telegram_id=target.telegram_id,
            action=action,
        )

        await message.answer(
            t(lang, "mentor.make_mentor_admin.success", target_telegram_id=target_telegram_id)
        )


@router.message(F.text.in_([t("ru", "mentor.menu.buttons.new_invite_code"), t("en", "mentor.menu.buttons.new_invite_code")]))
async def start_invite_code_creation(message: Message, state: FSMContext) -> None:
    """Start invite code creation flow."""
    lang = message.from_user.language_code or "en"
    async with get_session() as session:
        service = MentorService(session)

        try:
            mentor = await service.check_mentor_access(message.from_user.id)
        except MentorNotFoundError:
            await message.answer(t(lang, "mentor.invite_code.access_denied"))
            return

        # Get active directions
        directions = await service.get_active_directions()

        if not directions:
            await message.answer(t(lang, "mentor.invite_code.no_directions"))
            return

        await message.answer(
            t(lang, "mentor.invite_code.select_direction"),
            reply_markup=get_direction_selection_keyboard(directions, lang),
        )
        await state.set_state(MentorInviteCodeStates.selecting_direction)


@router.callback_query(MentorInviteCodeStates.selecting_direction, F.data.startswith("dir:"))
async def handle_direction_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle direction selection."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    direction_id = int(callback.data.split(":", 1)[1])

    # Store direction_id in FSM data
    await state.update_data(direction_id=direction_id)

    await callback.message.edit_text(
        t(lang, "mentor.invite_code.select_timezone"),
        reply_markup=get_timezone_keyboard(lang),
    )
    await state.set_state(MentorInviteCodeStates.selecting_timezone)


@router.callback_query(MentorInviteCodeStates.selecting_direction, F.data == "cancel")
async def handle_direction_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle direction selection cancellation."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()
    await callback.message.edit_text(t(lang, "mentor.invite_code.cancel"))
    await state.clear()


@router.callback_query(MentorInviteCodeStates.selecting_timezone, F.data.startswith("tz:"))
async def handle_timezone_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle timezone selection for invite code."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    timezone_data = callback.data.split(":", 1)[1]

    # Handle "other" - show mentor-specific fallback keyboard
    if timezone_data == "other":
        await callback.message.edit_text(
            t(lang, "mentor.invite_code.other_timezone"),
            reply_markup=get_mentor_timezone_fallback_keyboard(lang),
        )
        return

    # Handle "back"
    if timezone_data == "back":
        await callback.message.edit_text(
            t(lang, "mentor.invite_code.select_timezone"),
            reply_markup=get_timezone_keyboard(lang),
        )
        return

    # Validate timezone value - must not be a technical callback
    if timezone_data in ("input_time", "confirm"):
        logger.warning(
            "Invalid timezone callback in mentor flow",
            callback_data=timezone_data,
            mentor_id=callback.from_user.id,
        )
        await callback.message.edit_text(
            t(lang, "mentor.invite_code.error_timezone"),
            reply_markup=get_timezone_keyboard(lang),
        )
        return

    # Create invite code with validated timezone
    await create_invite_code(callback, state, timezone_data)


async def create_invite_code(
    callback: CallbackQuery, state: FSMContext, timezone_str: str
) -> None:
    """Create invite code and show it to mentor."""
    lang = callback.from_user.language_code or "en"
    data = await state.get_data()
    direction_id = data.get("direction_id")

    if not direction_id:
        await callback.message.edit_text(t(lang, "mentor.invite_code.error_no_direction"))
        await state.clear()
        return

    async with get_session() as session:
        service = MentorService(session)

        try:
            mentor = await service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.error_access_denied"))
            await state.clear()
            return

        # Get direction name for display
        from sputnik_offer_crm.models import Direction
        from sqlalchemy import select

        result = await session.execute(
            select(Direction).where(Direction.id == direction_id)
        )
        direction = result.scalar_one_or_none()

        if not direction or not direction.is_active:
            await callback.message.edit_text(t(lang, "mentor.invite_code.error_direction_unavailable"))
            await state.clear()
            return

        try:
            invite_code = await service.create_invite_code(
                mentor_id=mentor.id,
                direction_id=direction_id,
                suggested_timezone=timezone_str,
            )

            await callback.message.edit_text(
                t(lang, "mentor.invite_code.success", code=invite_code.code, direction=direction.name, timezone=timezone_str),
                parse_mode="HTML"
            )

            logger.info(
                "Invite code created",
                mentor_id=mentor.id,
                code=invite_code.code,
                direction_id=direction_id,
            )

        except InviteCodeGenerationError as e:
            logger.error("Failed to generate invite code", error=str(e))
            await callback.message.edit_text(t(lang, "mentor.invite_code.error_gen_failed"))
        except Exception as e:
            logger.error("Invite code creation failed", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "mentor.invite_code.error_unexpected"))
        finally:
            await state.clear()


@router.message(F.text.in_([t("ru", "mentor.menu.buttons.find_student"), t("en", "mentor.menu.buttons.find_student")]))
async def start_student_search(message: Message, state: FSMContext) -> None:
    """Start student search flow."""
    lang = message.from_user.language_code or "en"
    async with get_session() as session:
        service = MentorService(session)

        try:
            await service.check_mentor_access(message.from_user.id)
        except MentorNotFoundError:
            await message.answer(t(lang, "mentor.student_search.access_denied"))
            return

        await message.answer(
            t(lang, "mentor.student_search.prompt")
        )
        await state.set_state(MentorStudentViewStates.waiting_for_search_query)


@router.message(MentorStudentViewStates.waiting_for_search_query)
async def process_student_search(message: Message, state: FSMContext) -> None:
    """Process student search query."""
    lang = message.from_user.language_code or "en"
    if not message.text:
        await message.answer(t(lang, "mentor.student_search.invalid_input"))
        return

    query = message.text.strip()

    async with get_session() as session:
        service = MentorStudentService(session)
        results = await service.search_students(query)

        if not results:
            await message.answer(
                t(lang, "mentor.student_search.not_found", query=query),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            await state.clear()
            return

        if len(results) == 1:
            # Single result - show card immediately
            await state.clear()
            await show_student_card(message, results[0].student.id)
            return

        # Multiple results - show selection
        buttons = []
        for result in results:
            student = result.student
            display_name = student.first_name
            if student.last_name:
                display_name += f" {student.last_name}"
            if student.username:
                display_name += f" (@{student.username})"
            if result.direction_name:
                display_name += f" — {result.direction_name}"

            buttons.append([
                InlineKeyboardButton(
                    text=t(
                        lang, "mentor.student_search.result_item",
                        first_name=student.first_name,
                        last_name=f" {student.last_name}" if student.last_name else "",
                        username=f" (@{student.username})" if student.username else "",
                        direction=f" — {result.direction_name}" if result.direction_name else ""
                    ),
                    callback_data=f"student:{student.id}"
                )
            ])

        buttons.append([
            InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data="cancel_search")
        ])

        await message.answer(
            t(lang, "mentor.student_search.results_title", count=len(results)),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )
        await state.clear()


@router.callback_query(F.data.startswith("student:"))
async def handle_student_selection(callback: CallbackQuery) -> None:
    """Handle student selection from search results.""" # lang is already defined in process_student_search
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])
    await callback.message.delete()
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(F.data == "cancel_search")
async def handle_search_cancel(callback: CallbackQuery) -> None:
    """Handle search cancellation."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()
    await callback.message.edit_text(t(lang, "mentor.student_search.cancel")) # This line is already translated
    await callback.message.answer(
        t(lang, "mentor.student_search.menu_prompt"),
        reply_markup=get_mentor_menu_keyboard(lang),
    )


async def show_student_card(message: Message, student_id: int, lang: str | None = None) -> None:
    """Show student card to mentor."""
    if lang is None:
        lang = message.from_user.language_code or "en"

    async with get_session() as session:
        service = MentorStudentService(session)
        card = await service.get_student_card(student_id)

        if not card:
            await message.answer(
                t(lang, "mentor.student_card.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        # Build card text
        lines = [t(lang, "mentor.student_card.title") + "\n"]

        # Basic info
        lines.append(t(lang, "mentor.student_card.first_name", first_name=card.student.first_name))
        if card.student.last_name:
            lines.append(t(lang, "mentor.student_card.last_name", last_name=card.student.last_name))
        if card.student.username:
            lines.append(t(lang, "mentor.student_card.username", username=card.student.username))
        lines.append(t(lang, "mentor.student_card.telegram_id", telegram_id=card.student.telegram_id))
        lines.append("")

        # Progress info
        lines.append(t(lang, "mentor.student_card.direction", direction_name=card.direction.name))
        lines.append(t(lang, "mentor.student_card.current_stage", stage_title=card.current_stage.title))
        started_date = card.progress.started_at.strftime("%d.%m.%Y")
        lines.append(t(lang, "mentor.student_card.start_date", start_date=started_date))
        lines.append(t(lang, "mentor.student_card.timezone", timezone=card.student.timezone))

        # Status with pause indication
        if not card.student.is_active:
            status_emoji = "⏸"
            status_text = t(lang, "mentor.student_card.status_dropped")
        elif card.student.is_paused:
            status_emoji = "⏸"
            status_text = t(lang, "mentor.student_card.status_paused")
        else:
            status_emoji = "✅"
            status_text = t(lang, "mentor.student_card.status_active")
        lines.append(t(lang, "mentor.student_card.status_line", status_emoji=status_emoji, status_text=status_text))

        # Offer info if completed
        if card.student.offer_received_at:
            lines.append("")
            lines.append(t(lang, "mentor.student_card.offer_title"))
            lines.append(t(lang, "mentor.student_card.offer_company", company=card.student.offer_company))
            lines.append(t(lang, "mentor.student_card.offer_position", position=card.student.offer_position))
            offer_date = card.student.offer_received_at.strftime("%d.%m.%Y")
            lines.append(t(lang, "mentor.student_card.offer_date", offer_date=offer_date))

        lines.append("")

        # Deadlines
        if card.deadlines:
            lines.append(t(lang, "mentor.student_card.deadlines_title"))
            for deadline in card.deadlines[:5]:  # Show max 5
                status_emoji = "⚠️" if deadline.is_overdue else "📌"
                date_str = deadline.deadline_date.strftime("%d.%m.%Y")
                overdue_text = t(lang, "mentor.student_card.overdue_label") if deadline.is_overdue else ""
                lines.append(t(lang, "mentor.student_card.deadline_item", status_emoji=status_emoji, title=deadline.title, date=date_str, overdue_text=overdue_text))
            lines.append("")
        else:
            lines.append(t(lang, "mentor.student_card.deadlines_empty") + "\n")

        # Weekly reports
        if card.recent_reports:
            lines.append(t(lang, "mentor.student_card.reports_title"))
            for report in card.recent_reports:
                week_str = report.week_start_date.strftime("%d.%m.%Y")
                lines.append("\n" + t(lang, "mentor.student_card.report_week", week_start_date=week_str))

                # Truncate long answers
                what_did = report.answer_what_did
                if len(what_did) > 150:
                    what_did = what_did[:150] + "..."
                lines.append(t(lang, "mentor.student_card.report_what_did", answer_what_did=what_did))

                if report.answer_problems_solved:
                    solved = report.answer_problems_solved
                    if len(solved) > 100:
                        solved = solved[:100] + "..."
                    lines.append(t(lang, "mentor.student_card.report_solved", answer_problems_solved=solved))

                if report.answer_problems_unsolved:
                    unsolved = report.answer_problems_unsolved
                    if len(unsolved) > 100:
                        unsolved = unsolved[:100] + "..."
                    lines.append(t(lang, "mentor.student_card.report_unsolved", answer_problems_unsolved=unsolved))
        else:
            lines.append(t(lang, "mentor.student_card.reports_empty"))

        # Add action buttons
        buttons = [
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.move_next"),
                    callback_data=f"move_next:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.select_stage"),
                    callback_data=f"select_stage:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.change_deadline"),
                    callback_data=f"change_deadline:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.bulk_deadlines"),
                    callback_data=f"bulk_deadlines:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.offer_completion"),
                    callback_data=f"offer_completion:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.add_task"),
                    callback_data=f"add_task:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.view_tasks"),
                    callback_data=f"view_student_tasks:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.view_reports"),
                    callback_data=f"view_student_reports:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.student_card.buttons.detailed_progress"),
                    callback_data=f"detailed_progress:{student_id}"
                )
            ],
        ]

        # Add pause/resume button based on current state
        if card.student.is_active:
            if card.student.is_paused:
                buttons.append([
                    InlineKeyboardButton(
                        text=t(lang, "mentor.student_card.buttons.resume"),
                        callback_data=f"resume:{student_id}"
                    )
                ])
            else:
                buttons.append([
                    InlineKeyboardButton(
                        text=t(lang, "mentor.student_card.buttons.pause"),
                        callback_data=f"pause:{student_id}"
                    )
                ])

        # Add dropout button
        buttons.append([
            InlineKeyboardButton(
                text=t(lang, "mentor.student_card.buttons.dropout"),
                callback_data=f"dropout:{student_id}"
            )
        ])

        await message.answer(
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        logger.info(
            "Mentor viewed student card",
            mentor_id=message.from_user.id,
            student_id=student_id,
        )


@router.callback_query(F.data.startswith("move_next:"))
async def handle_move_to_next_stage_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to move student to next stage."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.move_stage.access_denied_mentor"))
            return

        # Get next stage info
        progress_service = MentorProgressService(session)
        try:
            info = await progress_service.get_next_stage_info(student_id)
        except ProgressStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.move_stage.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except StudentHasNoProgressError:
            await callback.message.edit_text(
                t(lang, "mentor.move_stage.no_progress"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except AlreadyOnFinalStageError:
            await callback.message.edit_text(
                t(lang, "mentor.move_stage.already_final_simple"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except MoveToNextStageError as e:
            logger.error("Failed to get next stage info", error=str(e))
            await callback.message.edit_text(
                t(lang, "mentor.move_stage.error_get_next"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        # Show confirmation
        student_name = info.student.first_name
        if info.student.last_name:
            student_name += f" {info.student.last_name}"

        confirmation_text = t(
            lang, "mentor.move_stage.confirm_title",
            student_name=student_name,
            current_stage_title=info.current_stage.title,
            next_stage_title=info.next_stage.title
        )

        buttons = [
            [
                InlineKeyboardButton(text=t(lang, "mentor.common.buttons.confirm"), callback_data=f"confirm_move:{student_id}"),
                InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data=f"cancel_move:{student_id}"),
            ]
        ]

        await callback.message.edit_text(
            confirmation_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        # Store student_id in state for confirmation
        await state.update_data(student_id=student_id)
        await state.set_state(MentorStudentViewStates.confirming_next_stage)


@router.callback_query(MentorStudentViewStates.confirming_next_stage, F.data.startswith("confirm_move:"))
async def handle_confirm_move_to_next_stage(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle confirmation of move to next stage."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Perform the move
        progress_service = MentorProgressService(session)
        try:
            # Get stage info before move
            info = await progress_service.get_next_stage_info(student_id)
            old_stage = info.current_stage
            student = info.student

            next_stage = await progress_service.move_to_next_stage(student_id)

            await callback.message.edit_text(
                t(lang, "mentor.move_stage.success", next_stage_title=next_stage.title)
            )

            logger.info(
                "Student moved to next stage",
                mentor_id=callback.from_user.id,
                student_id=student_id,
                new_stage_id=next_stage.id,
            )

            # Send notification to student
            notification_service = EventNotificationService()
            await notification_service.notify_stage_transition(
                student=student,
                old_stage=old_stage,
                new_stage=next_stage,
            )

            # Show updated card
            await show_student_card(callback.message, student_id, lang=lang)

        except ProgressStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.move_stage.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StudentHasNoProgressError:
            await callback.message.edit_text(
                t(lang, "mentor.move_stage.no_progress"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except AlreadyOnFinalStageError:
            await callback.message.edit_text(
                t(lang, "mentor.move_stage.already_final_simple"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except MoveToNextStageError as e:
            logger.error("Failed to move student to next stage", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.move_stage.error_move"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.callback_query(MentorStudentViewStates.confirming_next_stage, F.data.startswith("cancel_move:"))
async def handle_cancel_move_to_next_stage(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of move to next stage."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.move_stage.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(F.data.startswith("select_stage:"))
async def handle_select_stage_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to select stage manually."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.manual_stage.access_denied_mentor"))
            return

        # Get available stages
        progress_service = MentorProgressService(session)
        try:
            stages = await progress_service.get_available_stages(student_id)
        except ProgressStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except StudentHasNoProgressError:
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.no_progress"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except Exception as e:
            logger.error("Failed to get available stages", error=str(e))
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.error_list"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        if not stages:
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.empty_list"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        # Show stage selection
        buttons = []
        for stage in stages:
            buttons.append([
                InlineKeyboardButton(
                    text=f"{stage.stage_number}. {stage.title}",
                    callback_data=f"stage:{student_id}:{stage.id}"
                )
            ])

        buttons.append([
            InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data=f"cancel_select:{student_id}")
        ])

        await callback.message.edit_text(
            t(lang, "mentor.manual_stage.select_prompt"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        await state.update_data(student_id=student_id)
        await state.set_state(MentorStudentViewStates.selecting_manual_stage)


@router.callback_query(MentorStudentViewStates.selecting_manual_stage, F.data.startswith("stage:"))
async def handle_stage_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle stage selection."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    parts = callback.data.split(":", 2)
    student_id = int(parts[1])
    stage_id = int(parts[2])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Get stage info and student info
        progress_service = MentorProgressService(session)
        from sputnik_offer_crm.models import Stage, Student, StudentProgress
        from sqlalchemy import select

        try:
            # Get student
            result = await session.execute(
                select(Student).where(Student.id == student_id)
            )
            student = result.scalar_one_or_none()

            if not student:
                await callback.message.edit_text(
                    t(lang, "mentor.manual_stage.not_found"),
                    reply_markup=get_mentor_menu_keyboard(lang),
                )
                await state.clear()
                return

            # Get student progress
            result = await session.execute(
                select(StudentProgress).where(StudentProgress.student_id == student_id)
            )
            progress = result.scalar_one_or_none()

            if not progress:
                await callback.message.edit_text(
                    t(lang, "mentor.manual_stage.no_progress"),
                    reply_markup=get_mentor_menu_keyboard(lang),
                )
                await state.clear()
                return

            # Get current stage
            result = await session.execute(
                select(Stage).where(Stage.id == progress.current_stage_id)
            )
            current_stage = result.scalar_one()

            # Get target stage
            result = await session.execute(
                select(Stage).where(Stage.id == stage_id)
            )
            target_stage = result.scalar_one_or_none()

            if not target_stage:
                await callback.message.edit_text(
                    t(lang, "mentor.manual_stage.error_stage_not_found"),
                    reply_markup=get_mentor_menu_keyboard(lang),
                )
                await state.clear()
                return

            # Check if already on this stage
            if progress.current_stage_id == stage_id:
                await callback.message.edit_text(
                    t(lang, "mentor.manual_stage.already_on_stage", current_stage_title=current_stage.title),
                    reply_markup=get_mentor_menu_keyboard(lang),
                )
                await state.clear()
                return

            # Show confirmation
            student_name = student.first_name
            if student.last_name:
                student_name += f" {student.last_name}"

            confirmation_text = t(
                lang, "mentor.manual_stage.confirm_title",
                student_name=student_name,
                current_stage_title=current_stage.title,
                target_stage_title=target_stage.title
            )

            buttons = [
                [
                    InlineKeyboardButton(
                        text=t(lang, "mentor.common.buttons.confirm"),
                        callback_data=f"confirm_manual:{student_id}:{stage_id}"
                    ),
                    InlineKeyboardButton(
                        text=t(lang, "mentor.common.buttons.cancel"),
                        callback_data=f"cancel_manual:{student_id}"
                    ),
                ]
            ]

            await callback.message.edit_text(
                confirmation_text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )

            await state.update_data(student_id=student_id, stage_id=stage_id)
            await state.set_state(MentorStudentViewStates.confirming_manual_stage)

        except Exception as e:
            logger.error("Failed to prepare stage selection confirmation", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.error_prep"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            await state.clear()


@router.callback_query(MentorStudentViewStates.selecting_manual_stage, F.data.startswith("cancel_select:"))
async def handle_cancel_stage_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of stage selection."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.manual_stage.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(MentorStudentViewStates.confirming_manual_stage, F.data.startswith("confirm_manual:"))
async def handle_confirm_manual_stage(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle confirmation of manual stage selection."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    parts = callback.data.split(":", 2)
    student_id = int(parts[1])
    stage_id = int(parts[2])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Perform the move
        progress_service = MentorProgressService(session)
        try:
            # Get current stage info before move
            from sputnik_offer_crm.models import Student, StudentProgress, Stage
            from sqlalchemy import select

            result = await session.execute(
                select(Student, StudentProgress, Stage)
                .join(StudentProgress, StudentProgress.student_id == Student.id)
                .join(Stage, Stage.id == StudentProgress.current_stage_id)
                .where(Student.id == student_id)
            )
            row = result.one_or_none()
            if row:
                student, _, old_stage = row
            else:
                student = None
                old_stage = None

            target_stage = await progress_service.move_to_stage(student_id, stage_id)

            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.success", target_stage_title=target_stage.title)
            )

            logger.info(
                "Student moved to stage manually",
                mentor_id=callback.from_user.id,
                student_id=student_id,
                new_stage_id=target_stage.id,
            )

            # Send notification to student
            if student and old_stage:
                notification_service = EventNotificationService()
                await notification_service.notify_stage_transition(
                    student=student,
                    old_stage=old_stage,
                    new_stage=target_stage,
                )

            # Show updated card
            await show_student_card(callback.message, student_id, lang=lang)

        except ProgressStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StudentHasNoProgressError:
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.no_progress"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StageNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.error_stage_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StageNotInDirectionError:
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.error_not_in_direction"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except AlreadyOnThisStageError:
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.already_on_stage_simple"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except ManualStageSelectionError as e:
            logger.error("Failed to move student to stage manually", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.manual_stage.error_move"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.callback_query(MentorStudentViewStates.confirming_manual_stage, F.data.startswith("cancel_manual:"))
async def handle_cancel_manual_stage(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of manual stage selection."""
    lang = callback.from_user.language_code or "en"
    
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.manual_stage.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id)


@router.callback_query(F.data.startswith("change_deadline:"))
async def handle_change_deadline_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to change current stage deadline."""
    await callback.answer()

    lang = callback.from_user.language_code or "en"
    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied"))
            return

        # Get current stage and deadline
        deadline_service = MentorDeadlineService(session)
        try:
            current_stage, current_deadline = await deadline_service.get_current_stage_deadline(
                student_id
            )
        except DeadlineStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except DeadlineStudentHasNoProgressError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.no_progress"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except Exception as e:
            logger.error("Failed to get current stage deadline", error=str(e))
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.error_get_info"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        # Show deadline options
        from datetime import date, timedelta

        today = date.today()
        deadline_text = t(lang, "mentor.deadline_management.title", stage_title=current_stage.title) + "\n\n"

        if current_deadline:
            deadline_str = current_deadline.strftime("%d.%m.%Y")
            deadline_text += t(lang, "mentor.deadline_management.current_val", deadline_date=deadline_str) + "\n\n"
        else:
            deadline_text += t(lang, "mentor.deadline_management.no_deadline") + "\n\n"

        deadline_text += t(lang, "mentor.deadline_management.prompt")

        buttons = [
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.deadline.options.plus_3", date=(today + timedelta(days=3)).strftime('%d.%m')),
                    callback_data=f"deadline_days:{student_id}:3"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.deadline.options.plus_7", date=(today + timedelta(days=7)).strftime('%d.%m')),
                    callback_data=f"deadline_days:{student_id}:7"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.deadline.options.plus_14", date=(today + timedelta(days=14)).strftime('%d.%m')),
                    callback_data=f"deadline_days:{student_id}:14"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.deadline.options.custom"),
                    callback_data=f"deadline_custom:{student_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t(lang, "mentor.common.buttons.cancel"),
                    callback_data=f"cancel_deadline:{student_id}"
                )
            ],
        ]

        await callback.message.edit_text(
            deadline_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        await state.update_data(student_id=student_id, current_stage_id=current_stage.id)
        await state.set_state(MentorStudentViewStates.selecting_deadline_option)


@router.callback_query(MentorStudentViewStates.selecting_deadline_option, F.data.startswith("deadline_days:"))
async def handle_deadline_days_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle deadline selection with predefined days offset."""
    await callback.answer()

    parts = callback.data.split(":", 2)
    student_id = int(parts[1])
    days = int(parts[2])

    from datetime import date, timedelta

    new_deadline = date.today() + timedelta(days=days)

    # Show confirmation
    await show_deadline_confirmation(callback, state, student_id, new_deadline)


@router.callback_query(MentorStudentViewStates.selecting_deadline_option, F.data.startswith("deadline_custom:"))
async def handle_deadline_custom_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request for custom deadline date."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.deadline_management.custom_prompt"))
    
    await state.update_data(student_id=student_id)
    await state.set_state(MentorStudentViewStates.waiting_for_custom_deadline)


@router.message(MentorStudentViewStates.waiting_for_custom_deadline)
async def handle_custom_deadline_input(message: Message, state: FSMContext) -> None:
    """Handle custom deadline date input."""
    lang = message.from_user.language_code or "en"
    if not message.text:
        await message.answer(t(lang, "mentor.deadline_management.error_no_msg"))
        return

    date_str = message.text.strip()

    # Parse date
    from datetime import datetime

    try:
        new_deadline = datetime.strptime(date_str, "%d.%m.%Y").date()
    except ValueError:
        await message.answer(t(lang, "mentor.deadline_management.error_format"))
        return

    # Validate date is not in the past
    from datetime import date

    if new_deadline < date.today():
        await message.answer(t(lang, "mentor.deadline_management.error_past"))
        return

    data = await state.get_data()
    student_id = data.get("student_id")

    if not student_id:
        await message.answer(t(lang, "mentor.deadline_management.error_session"), reply_markup=get_mentor_menu_keyboard(lang))
        await state.clear()
        return

    # Show confirmation
    await show_deadline_confirmation_message(message, state, student_id, new_deadline)


async def show_deadline_confirmation(
    callback: CallbackQuery, state: FSMContext, student_id: int, new_deadline: date
) -> None:
    """Show deadline change confirmation (for callback)."""
    lang = callback.from_user.language_code or "en"
    async with get_session() as session:
        deadline_service = MentorDeadlineService(session)
        try:
            current_stage, current_deadline = await deadline_service.get_current_stage_deadline(
                student_id
            )

            deadline_str = new_deadline.strftime("%d.%m.%Y")
            confirmation_text = t(lang, "mentor.deadline_management.confirm_title", stage_title=current_stage.title) + "\n\n"

            if current_deadline:
                old_deadline_str = current_deadline.strftime("%d.%m.%Y")
                confirmation_text += t(lang, "mentor.deadline_management.confirm_current", old_deadline_str=old_deadline_str) + "\n"

            confirmation_text += t(lang, "mentor.deadline_management.confirm_new", new_deadline_str=deadline_str) + "\n\n"
            confirmation_text += t(lang, "mentor.deadline_management.confirm_prompt")

            buttons = [
                [
                    InlineKeyboardButton(
                        text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.confirm"),
                        callback_data=f"confirm_deadline:{student_id}:{new_deadline.isoformat()}"
                    ),
                    InlineKeyboardButton(
                        text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.cancel"),
                        callback_data=f"cancel_deadline:{student_id}"
                    ),
                ]
            ]

            await callback.message.edit_text(
                confirmation_text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )

            await state.update_data(student_id=student_id, new_deadline=new_deadline.isoformat())
            await state.set_state(MentorStudentViewStates.confirming_deadline)

        except Exception as e:
            logger.error("Failed to show deadline confirmation", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.error_prep"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            await state.clear()


async def show_deadline_confirmation_message(
    message: Message, state: FSMContext, student_id: int, new_deadline: date
) -> None:
    """Show deadline change confirmation (for message)."""
    lang = message.from_user.language_code or "en"
    async with get_session() as session:
        deadline_service = MentorDeadlineService(session)
        try:
            current_stage, current_deadline = await deadline_service.get_current_stage_deadline(
                student_id
            )

            deadline_str = new_deadline.strftime("%d.%m.%Y")
            confirmation_text = t(lang, "mentor.deadline_management.confirm_title", stage_title=current_stage.title) + "\n\n"

            if current_deadline:
                old_deadline_str = current_deadline.strftime("%d.%m.%Y")
                confirmation_text += t(lang, "mentor.deadline_management.confirm_current", old_deadline_str=old_deadline_str) + "\n"

            confirmation_text += t(lang, "mentor.deadline_management.confirm_new", new_deadline_str=deadline_str) + "\n\n"
            confirmation_text += t(lang, "mentor.deadline_management.confirm_prompt")

            buttons = [
                [
                    InlineKeyboardButton(
                        text=t(message.from_user.language_code or "ru", "mentor.common.buttons.confirm"),
                        callback_data=f"confirm_deadline:{student_id}:{new_deadline.isoformat()}"
                    ),
                    InlineKeyboardButton(
                        text=t(message.from_user.language_code or "ru", "mentor.common.buttons.cancel"),
                        callback_data=f"cancel_deadline:{student_id}"
                    ),
                ]
            ]

            await message.answer(
                confirmation_text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )

            await state.update_data(student_id=student_id, new_deadline=new_deadline.isoformat())
            await state.set_state(MentorStudentViewStates.confirming_deadline)

        except Exception as e:
            logger.error("Failed to show deadline confirmation", error=str(e), exc_info=True)
            await message.answer(
                t(lang, "mentor.deadline_management.error_prep"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            await state.clear()


@router.callback_query(MentorStudentViewStates.selecting_deadline_option, F.data.startswith("cancel_deadline:"))
@router.callback_query(MentorStudentViewStates.confirming_deadline, F.data.startswith("cancel_deadline:"))
async def handle_cancel_deadline(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of deadline change."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.deadline_management.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(MentorStudentViewStates.confirming_deadline, F.data.startswith("confirm_deadline:"))
async def handle_confirm_deadline(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle confirmation of deadline change."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    parts = callback.data.split(":", 2)
    student_id = int(parts[1])
    deadline_iso = parts[2]

    from datetime import date

    new_deadline = date.fromisoformat(deadline_iso)

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Set deadline
        deadline_service = MentorDeadlineService(session)
        try:
            # Get student info
            from sputnik_offer_crm.models import Student
            from sqlalchemy import select

            result = await session.execute(
                select(Student).where(Student.id == student_id)
            )
            student = result.scalar_one_or_none()

            current_stage = await deadline_service.set_current_stage_deadline(
                student_id, new_deadline
            )

            deadline_str = new_deadline.strftime("%d.%m.%Y")
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.success", stage_title=current_stage.title, deadline_str=deadline_str)
            )

            logger.info(
                "Deadline changed for current stage",
                mentor_id=callback.from_user.id,
                student_id=student_id,
                stage_id=current_stage.id,
                new_deadline=deadline_iso,
            )

            # Send notification to student
            if student:
                notification_service = EventNotificationService()
                await notification_service.notify_deadline_changed(
                    student=student,
                    stage=current_stage,
                    new_deadline=new_deadline,
                )

            # Show updated card
            await show_student_card(callback.message, student_id, lang=lang)

        except DeadlineStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except DeadlineStudentHasNoProgressError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.no_progress"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except InvalidDeadlineDateError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.error_format"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except DeadlineManagementError as e:
            logger.error("Failed to set deadline", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.error_change"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.callback_query(F.data.startswith("bulk_deadlines:"))
async def handle_bulk_deadlines_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to set bulk deadlines for all stages."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied"))
            return

        # Calculate deadlines for all stages
        deadline_service = MentorDeadlineService(session)
        try:
            student, direction, previews = await deadline_service.calculate_all_stage_deadlines(
                student_id
            )
        except DeadlineStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except DeadlineStudentHasNoProgressError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.no_progress"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except NoStagesFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.bulk_deadlines.error_stages_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        except Exception as e:
            logger.error("Failed to calculate bulk deadlines", error=str(e))
            await callback.message.edit_text(
                t(lang, "mentor.bulk_deadlines.error_set"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        # Show preview
        student_name = student.first_name
        if student.last_name:
            student_name += f" {student.last_name}"

        preview_text = t(
            lang, "mentor.bulk_deadlines.preview_title",
            student_name=student_name,
            direction_name=direction.name
        )

        for preview in previews:
            deadline_str = preview.calculated_deadline.strftime("%d.%m.%Y")
            preview_text += t(lang, "mentor.bulk_deadlines.preview_item", stage_title=preview.stage.title, deadline_date=deadline_str) + "\n"

        preview_text += t(lang, "mentor.bulk_deadlines.confirm_prompt")

        # Store preview data for confirmation
        stage_deadlines = [
            (preview.stage.id, preview.calculated_deadline.isoformat())
            for preview in previews
        ]

        buttons = [
            [
                InlineKeyboardButton(
                    text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.confirm"),
                    callback_data=f"confirm_bulk:{student_id}"
                ),
                InlineKeyboardButton(
                    text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.cancel"),
                    callback_data=f"cancel_bulk:{student_id}"
                ),
            ]
        ]

        await callback.message.edit_text(
            preview_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        await state.update_data(student_id=student_id, stage_deadlines=stage_deadlines)
        await state.set_state(MentorStudentViewStates.confirming_bulk_deadlines)


@router.callback_query(MentorStudentViewStates.confirming_bulk_deadlines, F.data.startswith("confirm_bulk:"))
async def handle_confirm_bulk_deadlines(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle confirmation of bulk deadlines."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    data = await state.get_data()
    stage_deadlines_iso = data.get("stage_deadlines", [])

    if not stage_deadlines_iso:
        await callback.message.edit_text(t(lang, "mentor.deadline_management.error_session"), reply_markup=get_mentor_menu_keyboard(lang))
        await state.clear()
        return

    # Convert ISO dates back to date objects
    stage_deadlines = [
        (stage_id, date.fromisoformat(deadline_iso))
        for stage_id, deadline_iso in stage_deadlines_iso
    ]

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Set bulk deadlines
        deadline_service = MentorDeadlineService(session)
        try:
            # Get student and stage info
            from sputnik_offer_crm.models import Student, Stage
            from sqlalchemy import select

            result = await session.execute(
                select(Student).where(Student.id == student_id)
            )
            student = result.scalar_one_or_none()

            # Get stage titles for notification
            stage_ids = [stage_id for stage_id, _ in stage_deadlines]
            result = await session.execute(
                select(Stage).where(Stage.id.in_(stage_ids))
            )
            stages_dict = {stage.id: stage for stage in result.scalars().all()}

            count = await deadline_service.set_all_stage_deadlines(
                student_id, stage_deadlines
            )

            await callback.message.edit_text(t(lang, "mentor.bulk_deadlines.success", count=count))

            logger.info(
                "Bulk deadlines set",
                mentor_id=callback.from_user.id,
                student_id=student_id,
                count=count,
            )

            # Send notification to student
            if student:
                stage_deadline_list = [
                    (stages_dict[stage_id].title, deadline)
                    for stage_id, deadline in stage_deadlines
                    if stage_id in stages_dict
                ]
                notification_service = EventNotificationService()
                await notification_service.notify_bulk_deadlines_set(
                    student=student,
                    stage_deadlines=stage_deadline_list,
                )

            # Show updated card
            await show_student_card(callback.message, student_id, lang=lang)

        except DeadlineStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except DeadlineStudentHasNoProgressError:
            await callback.message.edit_text(
                t(lang, "mentor.deadline_management.no_progress"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except DeadlineManagementError as e:
            logger.error("Failed to set bulk deadlines", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.bulk_deadlines.error_set"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.callback_query(MentorStudentViewStates.confirming_bulk_deadlines, F.data.startswith("cancel_bulk:"))
async def handle_cancel_bulk_deadlines(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of bulk deadlines."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.bulk_deadlines.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(F.data.startswith("dropout:"))
async def handle_dropout_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to dropout student."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        # Get student info
        from sputnik_offer_crm.models import Student
        from sqlalchemy import select

        result = await session.execute(
            select(Student).where(Student.id == student_id)
        )
        student = result.scalar_one_or_none()

        if not student:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.student_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        if not student.is_active:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.already_dropped"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return
        
        # Show confirmation
        student_name = student.first_name
        if student.last_name:
            student_name += f" {student.last_name}"

        confirmation_text = t(lang, "mentor.dropout.confirm_title", student_name=student_name) + "\n\n"
        confirmation_text += t(lang, "mentor.dropout.attention_header") + "\n"
        confirmation_text += t(lang, "mentor.dropout.attention_items") + "\n\n"
        confirmation_text += t(lang, "mentor.dropout.confirm_prompt")

        buttons = [
            [
                InlineKeyboardButton(
                    text=t(callback.from_user.language_code or "ru", "mentor.dropout.button_confirm"),
                    callback_data=f"confirm_dropout:{student_id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.cancel"),
                    callback_data=f"cancel_dropout:{student_id}"
                ),
            ],
        ]

        await callback.message.edit_text(
            confirmation_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        await state.update_data(student_id=student_id)
        await state.set_state(MentorStudentViewStates.confirming_dropout)


@router.callback_query(MentorStudentViewStates.confirming_dropout, F.data.startswith("confirm_dropout:"))
async def handle_confirm_dropout(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle confirmation of student dropout."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Perform dropout
        status_service = MentorStudentStatusService(session)
        try:
            student = await status_service.dropout_student(student_id)

            student_name = student.first_name
            if student.last_name:
                student_name += f" {student.last_name}"

            await callback.message.edit_text(
                t(lang, "mentor.dropout.success", student_name=student_name)
            )

            logger.info(
                "Student dropped out",
                mentor_id=callback.from_user.id,
                student_id=student_id,
            )

            # Send notification to student
            notification_service = EventNotificationService()
            await notification_service.notify_student_dropped(student=student)

            # Show updated card
            await show_student_card(callback.message, student_id, lang=lang)

        except StatusStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.student_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StudentAlreadyInactiveError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.already_dropped"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StudentStatusManagementError as e:
            logger.error("Failed to dropout student", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.dropout.error_set"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.callback_query(MentorStudentViewStates.confirming_dropout, F.data.startswith("cancel_dropout:"))
async def handle_cancel_dropout(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of student dropout."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.dropout.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(F.data.startswith("offer_completion:"))
async def handle_offer_completion_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to complete student with offer."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        # Get student info
        from sputnik_offer_crm.models import Student
        from sqlalchemy import select

        result = await session.execute(
            select(Student).where(Student.id == student_id)
        )
        student = result.scalar_one_or_none()

        if not student:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.student_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        if not student.is_active:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.inactive_offer"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        if student.offer_received_at is not None:
            offer_date = student.offer_received_at.strftime("%d.%m.%Y")
            await callback.message.edit_text(
                t(lang, "mentor.offer_completion.already_done", student_offer_company=student.offer_company, student_offer_position=student.offer_position, offer_date=offer_date),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        # Start flow - ask for company
        student_name = student.first_name
        if student.last_name:
            student_name += f" {student.last_name}"

        await callback.message.edit_text(t(lang, "mentor.offer_completion.prompt_company", student_name=student_name)) # This line is already translated

        await state.update_data(student_id=student_id)
        await state.set_state(MentorStudentViewStates.waiting_for_company)


@router.message(MentorStudentViewStates.waiting_for_company)
async def handle_company_input(message: Message, state: FSMContext) -> None:
    """Handle company name input."""
    lang = message.from_user.language_code or "en"
    if not message.text:
        await message.answer(t(lang, "mentor.offer_completion.error_no_msg_company"))
        return

    company = message.text.strip()

    if not company:
        await message.answer(t(lang, "mentor.offer_completion.error_empty_company"))
        return

    if len(company) > 500:
        await message.answer(t(lang, "mentor.offer_completion.error_too_long_company"))
        return

    await state.update_data(company=company) # Store company and ask for position
    await message.answer(t(lang, "mentor.offer_completion.prompt_position", company=company))
    await state.set_state(MentorStudentViewStates.waiting_for_position)


@router.message(MentorStudentViewStates.waiting_for_position)
async def handle_position_input(message: Message, state: FSMContext) -> None:
    """Handle position title input."""
    lang = message.from_user.language_code or "en"
    
    if not message.text:
        await message.answer(t(lang, "mentor.offer_completion.error_no_msg_position"))
        return

    position = message.text.strip()

    if not position:
        await message.answer(t(lang, "mentor.offer_completion.error_empty_position"))
        return

    if len(position) > 500:
        await message.answer(t(lang, "mentor.offer_completion.error_too_long_position"))
        return

    # Store position and show confirmation
    await state.update_data(position=position)

    data = await state.get_data()
    student_id = data.get("student_id")
    company = data.get("company")

    if not student_id or not company:
        await message.answer(t(lang, "mentor.deadline_management.error_session"), reply_markup=get_mentor_menu_keyboard(lang))
        await state.clear()
        return

    # Get student name for confirmation
    async with get_session() as session:
        from sputnik_offer_crm.models import Student
        from sqlalchemy import select

        result = await session.execute(
            select(Student).where(Student.id == student_id)
        )
        student = result.scalar_one_or_none()

        if not student:
            await message.answer(t(lang, "mentor.status_errors.student_not_found"), reply_markup=get_mentor_menu_keyboard(lang))
            await state.clear()
            return

        student_name = student.first_name
        if student.last_name:
            student_name += f" {student.last_name}"

        confirmation_text = t(
            lang, "mentor.offer_completion.confirm_title",
            student_name=student_name,
            company=company,
            position=position
        )

        buttons = [
            [
                InlineKeyboardButton(
                    text=t(message.from_user.language_code or "ru", "mentor.common.buttons.confirm"),
                    callback_data=f"confirm_offer:{student_id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t(message.from_user.language_code or "ru", "mentor.common.buttons.cancel"),
                    callback_data=f"cancel_offer:{student_id}"
                ),
            ],
        ]

        await message.answer(
            confirmation_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        await state.set_state(MentorStudentViewStates.confirming_offer_completion)


@router.callback_query(MentorStudentViewStates.confirming_offer_completion, F.data.startswith("confirm_offer:"))
async def handle_confirm_offer_completion(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle confirmation of offer completion."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    data = await state.get_data()
    company = data.get("company")
    position = data.get("position")

    if not company or not position:
        await callback.message.edit_text(t(lang, "mentor.offer_completion.error_session"), reply_markup=get_mentor_menu_keyboard(lang))
        await state.clear()
        return

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Complete with offer
        offer_service = MentorOfferCompletionService(session)
        try:
            student = await offer_service.complete_with_offer(
                student_id, company, position
            )

            student_name = student.first_name
            if student.last_name:
                student_name += f" {student.last_name}"

            offer_date = student.offer_received_at.strftime("%d.%m.%Y")

            await callback.message.edit_text(
                t(
                    lang, "mentor.offer_completion.success",
                    student_name=student_name,
                    company=company,
                    position=position,
                    offer_date=offer_date
                )
            )

            logger.info(
                "Student completed with offer",
                mentor_id=callback.from_user.id,
                student_id=student_id,
                company=company,
                position=position,
            )

            # Send notification to student
            notification_service = EventNotificationService()
            await notification_service.notify_offer_received(
                student=student,
                company=company,
                position=position,
            )
            card = await MentorStudentService(session).get_student_card(student_id)
            direction_name = card.direction.name if card else t(lang, "mentor.common.unknown")
            await notification_service.notify_offer_broadcast(
                student_name=student_name,
                direction_name=direction_name,
                company=company,
                position=position,
                offer_date=offer_date,
                student_id=student_id,
            )

            # Show updated card
            await show_student_card(callback.message, student_id, lang=lang)

        except OfferCompletionStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.student_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StudentInactiveError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.inactive_offer"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StudentAlreadyCompletedError:
            await callback.message.edit_text(
                t(lang, "mentor.offer_completion.already_done_simple"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except OfferCompletionError as e:
            logger.error("Failed to complete student with offer", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.offer_completion.error_change"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.callback_query(MentorStudentViewStates.confirming_offer_completion, F.data.startswith("cancel_offer:"))
async def handle_cancel_offer_completion(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of offer completion."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.offer_completion.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(F.data.startswith("pause:"))
async def handle_pause_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to pause student."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        # Get student info
        from sputnik_offer_crm.models import Student
        from sqlalchemy import select

        result = await session.execute(
            select(Student).where(Student.id == student_id)
        )
        student = result.scalar_one_or_none()

        if not student:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.student_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        if not student.is_active:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.already_dropped"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        if student.is_paused:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.already_paused"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        # Show confirmation
        student_name = student.first_name
        if student.last_name:
            student_name += f" {student.last_name}"

        confirmation_text = t(lang, "mentor.pause.confirm_title", student_name=student_name) + "\n\n"
        confirmation_text += t(lang, "mentor.pause.attention_header") + "\n"
        confirmation_text += t(lang, "mentor.pause.attention_items") + "\n\n"
        confirmation_text += t(lang, "mentor.pause.confirm_prompt")

        buttons = [
            [
                InlineKeyboardButton(
                    text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.confirm"),
                    callback_data=f"confirm_pause:{student_id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.cancel"),
                    callback_data=f"cancel_pause:{student_id}"
                ),
            ],
        ]

        await callback.message.edit_text(
            confirmation_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        await state.update_data(student_id=student_id)
        await state.set_state(MentorStudentViewStates.confirming_pause)


@router.callback_query(MentorStudentViewStates.confirming_pause, F.data.startswith("confirm_pause:"))
async def handle_confirm_pause(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle confirmation of student pause."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Perform pause
        pause_service = MentorPauseResumeService(session)
        try:
            student = await pause_service.pause_student(student_id)

            student_name = student.first_name
            if student.last_name:
                student_name += f" {student.last_name}"

            await callback.message.edit_text(
                t(lang, "mentor.pause.success", student_name=student_name)
            )

            logger.info(
                "Student paused",
                mentor_id=callback.from_user.id,
                student_id=student_id,
            )

            # Send notification to student
            notification_service = EventNotificationService()
            await notification_service.notify_student_paused(student=student)

            # Show updated card
            await show_student_card(callback.message, student_id, lang=lang)

        except PauseResumeStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.student_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except PauseResumeStudentInactiveError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.already_dropped"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StudentAlreadyPausedError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.already_paused"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except PauseResumeError as e:
            logger.error("Failed to pause student", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.pause.error_set"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.callback_query(MentorStudentViewStates.confirming_pause, F.data.startswith("cancel_pause:"))
async def handle_cancel_pause(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of student pause."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.pause.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(F.data.startswith("resume:"))
async def handle_resume_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to resume student."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        # Get student info
        from sputnik_offer_crm.models import Student
        from sqlalchemy import select

        result = await session.execute(
            select(Student).where(Student.id == student_id)
        )
        student = result.scalar_one_or_none()

        if not student:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.student_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        if not student.is_active:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.already_dropped"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        if not student.is_paused:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.not_paused"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
            return

        # Show confirmation
        student_name = student.first_name
        if student.last_name:
            student_name += f" {student.last_name}"

        confirmation_text = t(lang, "mentor.resume.confirm_title", student_name=student_name) + "\n\n"
        confirmation_text += t(lang, "mentor.resume.attention_items") + "\n\n"
        confirmation_text += t(lang, "mentor.resume.confirm_prompt")

        buttons = [
            [
                InlineKeyboardButton(
                    text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.confirm"),
                    callback_data=f"confirm_resume:{student_id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.cancel"),
                    callback_data=f"cancel_resume:{student_id}"
                ),
            ],
        ]

        await callback.message.edit_text(
            confirmation_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        await state.update_data(student_id=student_id)
        await state.set_state(MentorStudentViewStates.confirming_resume)


@router.callback_query(MentorStudentViewStates.confirming_resume, F.data.startswith("confirm_resume:"))
async def handle_confirm_resume(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle confirmation of student resume."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.deadline_management.access_denied_general"))
            await state.clear()
            return

        # Perform resume
        pause_service = MentorPauseResumeService(session)
        try:
            student = await pause_service.resume_student(student_id)

            student_name = student.first_name
            if student.last_name:
                student_name += f" {student.last_name}"

            await callback.message.edit_text(
                t(lang, "mentor.resume.success", student_name=student_name)
            )

            logger.info(
                "Student resumed",
                mentor_id=callback.from_user.id,
                student_id=student_id,
            )

            # Send notification to student
            notification_service = EventNotificationService()
            await notification_service.notify_student_resumed(student=student)

            # Show updated card
            await show_student_card(callback.message, student_id, lang=lang)

        except PauseResumeStudentNotFoundError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.student_not_found"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except PauseResumeStudentInactiveError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.already_dropped"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except StudentNotPausedError:
            await callback.message.edit_text(
                t(lang, "mentor.status_errors.not_paused"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        except PauseResumeError as e:
            logger.error("Failed to resume student", error=str(e), exc_info=True)
            await callback.message.edit_text(
                t(lang, "mentor.resume.error_set"),
                reply_markup=get_mentor_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.callback_query(MentorStudentViewStates.confirming_resume, F.data.startswith("cancel_resume:"))
async def handle_cancel_resume(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of student resume."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.resume.cancel"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


# Task creation handlers


@router.callback_query(F.data.startswith("add_task:"))
async def handle_add_task_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle request to add task to student."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

    # Save student_id to state
    await state.update_data(student_id=student_id)
    await state.set_state(MentorTaskCreationStates.waiting_for_title)

    await callback.message.edit_text(
        t(lang, "mentor.tasks.create_title") + "\n\n" +
        t(lang, "mentor.tasks.create_prompt_title"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t(callback.from_user.language_code or "ru", "mentor.common.buttons.cancel"), callback_data=f"cancel_add_task:{student_id}")]
        ]),
    )


@router.message(MentorTaskCreationStates.waiting_for_title)
async def handle_task_title_input(message: Message, state: FSMContext) -> None:
    """Handle task title input."""
    title = message.text.strip()
    lang = message.from_user.language_code or "en"
    
    if not title:
        await message.answer(t(lang, "mentor.tasks.error_empty_title"))
        return

    # Save title
    await state.update_data(title=title)
    await state.set_state(MentorTaskCreationStates.waiting_for_description)

    data = await state.get_data()
    student_id = data["student_id"]

    await message.answer(
        t(lang, "mentor.tasks.create_prompt_description", title=title),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.skip"), callback_data="skip_task_description")],
                [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data=f"cancel_add_task:{student_id}")]
        ]),
    )


@router.callback_query(MentorTaskCreationStates.waiting_for_description, F.data == "skip_task_description")
async def handle_skip_task_description(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle skipping task description."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    await state.update_data(description=None)
    await state.set_state(MentorTaskCreationStates.waiting_for_deadline)

    data = await state.get_data()
    student_id = data["student_id"]

    await callback.message.edit_text(
        t(lang, "mentor.tasks.create_prompt_deadline"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.skip"), callback_data="skip_task_deadline")],
            [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data=f"cancel_add_task:{student_id}")]
        ]),
    )


@router.message(MentorTaskCreationStates.waiting_for_description)
async def handle_task_description_input(message: Message, state: FSMContext) -> None:
    """Handle task description input."""
    description = message.text.strip()
    lang = message.from_user.language_code or "en"
    
    await state.update_data(description=description)
    await state.set_state(MentorTaskCreationStates.waiting_for_deadline)

    data = await state.get_data()
    student_id = data["student_id"]

    await message.answer(
        t(lang, "mentor.tasks.create_desc_saved") + "\n\n" +
            t(lang, "mentor.tasks.create_prompt_deadline"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.skip"), callback_data="skip_task_deadline")],
                [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data=f"cancel_add_task:{student_id}")]
        ]),
    )


@router.callback_query(MentorTaskCreationStates.waiting_for_deadline, F.data == "skip_task_deadline")
async def handle_skip_task_deadline(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle skipping task deadline."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    await state.update_data(deadline=None)
    await state.set_state(MentorTaskCreationStates.waiting_for_mentor_task)

    data = await state.get_data()
    student_id = data["student_id"]

    await callback.message.edit_text(
        t(lang, "mentor.tasks.create_prompt_note"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.skip"), callback_data="skip_mentor_task")],
            [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data=f"cancel_add_task:{student_id}")]
        ]),
    )


@router.message(MentorTaskCreationStates.waiting_for_deadline)
async def handle_task_deadline_input(message: Message, state: FSMContext) -> None:
    """Handle task deadline input."""
    deadline_str = message.text.strip()
    lang = message.from_user.language_code or "en"

    # Parse deadline
    try:
        day, month, year = deadline_str.split(".")
        deadline = date(int(year), int(month), int(day))
    except (ValueError, AttributeError):
        await message.answer(
            t(lang, "mentor.tasks.error_format_deadline")
        )
        return

    await state.update_data(deadline=deadline)
    await state.set_state(MentorTaskCreationStates.waiting_for_mentor_task)

    data = await state.get_data()
    student_id = data["student_id"]

    await message.answer(
        t(lang, "mentor.tasks.deadline_saved", deadline_date=deadline.strftime('%d.%m.%Y')) + "\n\n" +
        t(lang, "mentor.tasks.create_prompt_note"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.skip"), callback_data="skip_mentor_task")],
            [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data=f"cancel_add_task:{student_id}")]
        ]),
    )


@router.callback_query(MentorTaskCreationStates.waiting_for_mentor_task, F.data == "skip_mentor_task")
async def handle_skip_mentor_task(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle skipping mentor task."""
    await callback.answer()

    await state.update_data(mentor_task=None)
    await show_task_confirmation(callback.message, state)


@router.message(MentorTaskCreationStates.waiting_for_mentor_task)
async def handle_mentor_task_input(message: Message, state: FSMContext) -> None:
    """Handle mentor task input."""
    mentor_task = message.text.strip()

    await state.update_data(mentor_task=mentor_task)
    await show_task_confirmation(message, state)


async def show_task_confirmation(message: Message, state: FSMContext) -> None:
    """Show task confirmation."""
    lang = message.from_user.language_code or "en"
    data = await state.get_data()
    student_id = data["student_id"]
    title = data["title"]
    description = data.get("description")
    deadline = data.get("deadline")
    mentor_task = data.get("mentor_task")

    lines = [t(lang, "mentor.tasks.confirm_title") + "\n"]
    lines.append(t(lang, "mentor.tasks.view_title_confirm", title=title))
    if description:
        lines.append(t(lang, "mentor.tasks.view_description_confirm", description=description))
    if deadline:
        lines.append(t(lang, "mentor.tasks.view_deadline_confirm", deadline_date=deadline.strftime('%d.%m.%Y')))
    if mentor_task:
        lines.append(t(lang, "mentor.tasks.view_note_confirm", mentor_task=mentor_task))

    await state.set_state(MentorTaskCreationStates.confirming_task)

    await message.answer(
        "\n".join(lines) + "\n\n" + t(lang, "mentor.tasks.view_prompt_confirm"),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text=t(lang, "mentor.tasks.buttons.create"), callback_data="confirm_add_task"),
                InlineKeyboardButton(text=t(lang, "mentor.common.buttons.cancel"), callback_data=f"cancel_add_task:{student_id}")
            ]
        ]),
    )


@router.callback_query(MentorTaskCreationStates.confirming_task, F.data == "confirm_add_task")
async def handle_confirm_add_task(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle task creation confirmation."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    data = await state.get_data()
    student_id = data["student_id"]
    title = data["title"]
    description = data.get("description")
    deadline = data.get("deadline")
    mentor_task = data.get("mentor_task")

    async with get_session() as session:
        from sputnik_offer_crm.services.student_task import StudentTaskService, StudentNotFoundError

        service = StudentTaskService(session)
        try:
            task = await service.create_task(
                student_id=student_id,
                title=title,
                description=description,
                deadline=deadline,
                mentor_task=mentor_task,
            )

            await callback.message.edit_text(
                t(lang, "mentor.tasks.success_create", task_title=task.title, task_id=task.id)
            )

            logger.info(
                "Mentor created task",
                mentor_id=callback.from_user.id,
                student_id=student_id,
                task_id=task.id,
            )

        except StudentNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.status_errors.student_not_found"))
        except Exception as e:
            logger.error("Failed to create task", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "mentor.tasks.error_create"))
        finally:
            await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(F.data.startswith("cancel_add_task:"))
async def handle_cancel_add_task(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle cancellation of task creation."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    await callback.message.edit_text(t(lang, "mentor.tasks.cancel_create"))
    await state.clear()

    # Show card again
    await show_student_card(callback.message, student_id, lang=lang)


@router.callback_query(F.data.startswith("view_student_tasks:"))
async def handle_view_student_tasks(callback: CallbackQuery) -> None:
    """Handle viewing student tasks."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        from sputnik_offer_crm.services.student_task import StudentTaskService, StudentNotFoundError

        service = StudentTaskService(session)
        try:
            tasks = await service.get_student_tasks(student_id)

            if not tasks:
                await callback.message.edit_text(
                    t(lang, "mentor.tasks.view_empty"),
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.back"), callback_data=f"back_to_card:{student_id}")]
                    ]),
                )
                return
            # Build tasks list with cancel buttons
            lines = [t(lang, "mentor.tasks.view_title") + "\n"]
            buttons = []

            for i, task in enumerate(tasks, 1):
                lines.append(t(lang, "mentor.tasks.view_item", idx=i, title=task.title))

                task_status = task.status if task.status in ("done", "cancelled", "overdue", "open") else "open"
                status_text = t(lang, f"mentor.tasks.status_{task_status}")

                lines.append(t(lang, "mentor.tasks.view_status", status_text=status_text))

                if task.deadline:
                    deadline_str = task.deadline.strftime("%d.%m.%Y")
                    lines.append(t(lang, "mentor.tasks.view_deadline", deadline_date=deadline_str))

                if task.description:
                    desc = task.description
                    if len(desc) > 100:
                        desc = desc[:100] + "..."
                    lines.append(t(lang, "mentor.tasks.view_description", description=desc))

                if task.mentor_task:
                    mentor_note = task.mentor_task
                    if len(mentor_note) > 100:
                        mentor_note = mentor_note[:100] + "..."
                    lines.append(t(lang, "mentor.tasks.view_note", mentor_task=mentor_note))

                # Add cancel button for open/overdue tasks
                if task.status in ("open", "overdue"):
                    buttons.append([
                        InlineKeyboardButton(
                            text=t(lang, "mentor.tasks.buttons.cancel_item", id=i),
                            callback_data=f"cancel_student_task:{task.id}:{student_id}"
                        )
                    ])

                lines.append("")

            # Add back button
            buttons.append([
                InlineKeyboardButton(text=t(lang, "mentor.common.buttons.back"), callback_data=f"back_to_card:{student_id}")
                ])

            await callback.message.edit_text(
                "\n".join(lines),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )

            logger.info(
                "Mentor viewed student tasks",
                mentor_id=callback.from_user.id,
                student_id=student_id,
                tasks_count=len(tasks),
            )

        except StudentNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.status_errors.student_not_found"))
        except Exception as e:
            logger.error("Failed to get student tasks", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "mentor.tasks.error_cancel"))


@router.callback_query(F.data.startswith("cancel_student_task:"))
async def handle_cancel_student_task(callback: CallbackQuery) -> None:
    """Handle cancelling student task."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    parts = callback.data.split(":", 2)
    task_id = int(parts[1])
    student_id = int(parts[2])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        from sputnik_offer_crm.services.student_task import (
            StudentTaskService,
            TaskNotFoundError,
            TaskAlreadyCancelledError,
            InvalidTaskTransitionError,
        )

        service = StudentTaskService(session)
        try:
            task = await service.cancel_task(task_id)

            await callback.message.edit_text(
                t(lang, "mentor.tasks.success_cancel", task_title=task.title)
            )

            logger.info(
                "Mentor cancelled task",
                mentor_id=callback.from_user.id,
                task_id=task_id,
                student_id=student_id,
            )

        except TaskNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.tasks.error_cancel"))
        except TaskAlreadyCancelledError:
            await callback.message.edit_text(t(lang, "mentor.tasks.error_cancel"))
        except InvalidTaskTransitionError:
            await callback.message.edit_text(t(lang, "mentor.tasks.error_cancel"))
        except Exception as e:
            logger.error("Failed to cancel task", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "mentor.tasks.error_cancel"))

    # Show tasks list again
    await handle_view_student_tasks(callback)


@router.callback_query(F.data.startswith("back_to_card:"))
async def handle_back_to_card(callback: CallbackQuery) -> None:
    """Handle back to student card."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])
    await show_student_card(callback.message, student_id, lang=lang)


# Weekly reports handlers


@router.callback_query(F.data.startswith("view_student_reports:"))
async def handle_view_student_reports(callback: CallbackQuery) -> None:
    """Handle viewing student weekly reports."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        from sputnik_offer_crm.services.mentor_weekly_reports import (
            MentorWeeklyReportsService,
            StudentNotFoundError,
        )

        service = MentorWeeklyReportsService(session)
        try:
            reports = await service.get_student_reports(student_id, limit=10)

            if not reports:
                await callback.message.edit_text(
                    t(lang, "mentor.reports.view_empty"),
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.back"), callback_data=f"back_to_card:{student_id}")]
                    ]),
                )
                return

            # Build reports list
            lines = [t(lang, "mentor.reports.view_title") + "\n"]
            buttons = []

            for i, report in enumerate(reports, 1):
                week_str = report.week_start_date.strftime("%d.%m.%Y")
                problem_indicator = " ⚠️" if report.has_problems_unsolved else ""
                lines.append(t(lang, "mentor.reports.view_item", idx=i, week_start_date=week_str, problem_indicator=problem_indicator))

                buttons.append([
                    InlineKeyboardButton(
                        text=t(lang, "mentor.reports.buttons.open_item", id=i),
                        callback_data=f"open_report:{report.id}:{student_id}"
                    )
                ])

            lines.append("")
            if len(reports) == 10:
                lines.append(t(lang, "mentor.reports.view_limit", limit=10))

            # Add back button
            buttons.append([
                InlineKeyboardButton(text=t(lang, "mentor.common.buttons.back"), callback_data=f"back_to_card:{student_id}")
            ])

            await callback.message.edit_text(
                "\n".join(lines),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )

            logger.info(
                "Mentor viewed student reports list",
                mentor_id=callback.from_user.id,
                student_id=student_id,
                reports_count=len(reports),
            )

        except StudentNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.status_errors.student_not_found"))
        except Exception as e:
            logger.error("Failed to get student reports", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "mentor.reports.error_list"))


@router.callback_query(F.data.startswith("open_report:"))
async def handle_open_report(callback: CallbackQuery) -> None:
    """Handle opening full report."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    parts = callback.data.split(":", 2)
    report_id = int(parts[1])
    student_id = int(parts[2])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        from sputnik_offer_crm.services.mentor_weekly_reports import (
            MentorWeeklyReportsService,
            ReportNotFoundError,
        )

        service = MentorWeeklyReportsService(session)
        try:
            report = await service.get_report_detail(report_id)

            # Build report text
            lines = [t(lang, "mentor.reports.view_detail_title") + "\n"]
            lines.append(t(lang, "mentor.reports.view_detail_student", student_name=report.student_name))
            lines.append(t(lang, "mentor.reports.view_detail_week", week_start_date=report.week_start_date.strftime('%d.%m.%Y')) + "\n")

            lines.append(t(lang, "mentor.reports.view_detail_q1"))
            lines.append(report.answer_what_did)
            lines.append("")

            if report.answer_problems_solved:
                lines.append(t(lang, "mentor.reports.view_detail_q2"))
                lines.append(report.answer_problems_solved)
                lines.append("")

            if report.answer_problems_unsolved:
                lines.append(t(lang, "mentor.reports.view_detail_q3"))
                lines.append(report.answer_problems_unsolved)
                lines.append("")

            await callback.message.edit_text(
                "\n".join(lines),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=t(lang, "mentor.reports.buttons.to_list"), callback_data=f"view_student_reports:{student_id}")]
                ]),
            )

            logger.info(
                "Mentor viewed report detail",
                mentor_id=callback.from_user.id,
                report_id=report_id,
                student_id=student_id,
            )

        except ReportNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.reports.error_not_found"))
        except Exception as e:
            logger.error("Failed to get report detail", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "mentor.reports.error_detail"))


@router.message(F.text.in_([t("ru", "mentor.menu.buttons.recent_reports"), t("en", "mentor.menu.buttons.recent_reports")]))
async def handle_recent_reports(message: Message) -> None:
    """Handle recent reports view request."""
    lang = message.from_user.language_code or "en"
    
    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(message.from_user.id)
        except MentorNotFoundError:
            await message.answer(t(lang, "mentor.invite_code.access_denied"))
            return

        from sputnik_offer_crm.services.mentor_weekly_reports import MentorWeeklyReportsService

        service = MentorWeeklyReportsService(session)
        try:
            reports = await service.get_recent_reports(limit=15)

            if not reports:
                await message.answer(
                    t(lang, "mentor.reports.recent_empty"),
                    reply_markup=get_mentor_menu_keyboard(lang),
                )
                return

            # Build reports list
            lines = ["📝 Последние отчёты учеников\n"]
            buttons = []

            for i, report in enumerate(reports, 1):
                week_str = report.week_start_date.strftime("%d.%m.%Y")
                problem_indicator = " ⚠️" if report.has_problems_unsolved else ""
                lines.append(t(lang, "mentor.reports.recent_item", idx=i, student_name=report.student_name, week_start_date=week_str, problem_indicator=problem_indicator))

                buttons.append([
                    InlineKeyboardButton(
                        text=t(lang, "mentor.reports.buttons.open_item", id=i),
                        callback_data=f"open_recent_report:{report.id}"
                    )
                ])

            lines.append("")
            if len(reports) == 15:
                lines.append(t(lang, "mentor.reports.view_limit", limit=15))

            await message.answer(
                "\n".join(lines),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )

            logger.info(
                "Mentor viewed recent reports",
                mentor_id=message.from_user.id,
                reports_count=len(reports),
            )

        except Exception as e:
            logger.error("Failed to get recent reports", error=str(e), exc_info=True)
            await message.answer(
                t(lang, "mentor.reports.error_list"),
                reply_markup=get_mentor_menu_keyboard(),
            )


@router.callback_query(F.data == "recent_reports_list")
async def handle_recent_reports_list(callback: CallbackQuery) -> None:
    """Handle returning to recent reports list."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    async with get_session() as session:
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        from sputnik_offer_crm.services.mentor_weekly_reports import MentorWeeklyReportsService

        service = MentorWeeklyReportsService(session)
        reports = await service.get_recent_reports(limit=15)

        if not reports: # This is already translated in mentor.reports.recent_empty
            await callback.message.edit_text(
                t(lang, "mentor.reports.recent_empty"),
                reply_markup=None,
            )
            return

        lines = [t(lang, "mentor.reports.recent_title") + "\n"]
        buttons = []
        for i, report in enumerate(reports, 1):
            week_str = report.week_start_date.strftime("%d.%m.%Y")
            problem_indicator = " ⚠️" if report.has_problems_unsolved else ""
            lines.append(t(lang, "mentor.reports.recent_item", idx=i, student_name=report.student_name, week_start_date=week_str, problem_indicator=problem_indicator)) # This is already translated
            buttons.append([
                InlineKeyboardButton(
                    text=t(lang, "mentor.reports.buttons.open_item", id=i),
                    callback_data=f"open_recent_report:{report.id}"
                )
            ])
        if len(reports) == 15:
            lines.append("\n" + t(lang, "mentor.reports.view_limit", limit=15))

        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )


@router.callback_query(F.data.startswith("open_recent_report:"))
async def handle_open_recent_report(callback: CallbackQuery) -> None:
    """Handle opening report from recent list."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    report_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        from sputnik_offer_crm.services.mentor_weekly_reports import (
            MentorWeeklyReportsService,
            ReportNotFoundError,
        )

        service = MentorWeeklyReportsService(session)
        try:
            report = await service.get_report_detail(report_id)

            # Build report text
            lines = [t(lang, "mentor.reports.view_detail_title") + "\n"]
            lines.append(t(lang, "mentor.reports.view_detail_student", student_name=report.student_name))
            lines.append(t(lang, "mentor.reports.view_detail_week", week_start_date=report.week_start_date.strftime('%d.%m.%Y')) + "\n")

            lines.append(t(lang, "mentor.reports.view_detail_q1"))
            lines.append(report.answer_what_did)
            lines.append("")

            if report.answer_problems_solved:
                lines.append(t(lang, "mentor.reports.view_detail_q2"))
                lines.append(report.answer_problems_solved)
                lines.append("")

            if report.answer_problems_unsolved:
                lines.append(t(lang, "mentor.reports.view_detail_q3"))
                lines.append(report.answer_problems_unsolved)
                lines.append("")

            await callback.message.edit_text(
                "\n".join(lines),
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [InlineKeyboardButton(text=t(lang, "mentor.reports.buttons.to_list"), callback_data="recent_reports_list")]
                    ]
                ),
            )

            logger.info(
                "Mentor viewed recent report detail",
                mentor_id=callback.from_user.id,
                report_id=report_id,
            )

        except ReportNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.reports.error_not_found"))
        except Exception as e:
            logger.error("Failed to get report detail", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "mentor.reports.error_detail"))


@router.callback_query(F.data.startswith("detailed_progress:"))
async def handle_detailed_progress(callback: CallbackQuery) -> None:
    """Handle detailed progress view."""
    lang = callback.from_user.language_code or "en"
    await callback.answer()

    student_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        # Check mentor access
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(callback.from_user.id)
        except MentorNotFoundError:
            await callback.message.edit_text(t(lang, "mentor.invite_code.access_denied"))
            return

        service = MentorStudentService(session)
        detailed = await service.get_detailed_progress(student_id)

        if not detailed:
            await callback.message.edit_text(
                t(lang, "mentor.student_card.not_found"),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=t(lang, "mentor.common.buttons.back"), callback_data=f"back_to_card:{student_id}")]
                ]),
            )
            return

        # Build detailed progress text
        lines = [t(lang, "mentor.detailed_progress.title")]

        # Basic info
        lines.append(t(lang, "mentor.detailed_progress.student_info"))
        lines.append(t(lang, "mentor.detailed_progress.first_name", first_name=detailed.student.first_name))
        if detailed.student.last_name:
            lines.append(t(lang, "mentor.detailed_progress.last_name", last_name=detailed.student.last_name))
        if detailed.student.username:
            lines.append(t(lang, "mentor.detailed_progress.username", username=detailed.student.username))
        lines.append(t(lang, "mentor.detailed_progress.telegram_id", telegram_id=detailed.student.telegram_id)) # Added telegram_id
        lines.append(t(lang, "mentor.detailed_progress.timezone", timezone=detailed.student.timezone))
        lines.append("")

        # Status
        if not detailed.student.is_active:
            status_text = t(lang, "mentor.student_card.status_dropped")
        elif detailed.student.is_paused:
            status_text = t(lang, "mentor.student_card.status_paused")
        elif detailed.student.offer_received_at:
            status_text = t(lang, "mentor.student_card.status_offer")
        else:
            status_text = t(lang, "mentor.student_card.status_active")
        lines.append(t(lang, "mentor.detailed_progress.status_label", status_text=status_text))
        lines.append("")

        # Offer info if completed
        if detailed.student.offer_received_at:
            lines.append(t(lang, "mentor.detailed_progress.offer_info_title"))
            lines.append(t(lang, "mentor.detailed_progress.offer_company", company=detailed.student.offer_company))
            lines.append(t(lang, "mentor.detailed_progress.offer_position", position=detailed.student.offer_position))
            offer_date = detailed.student.offer_received_at.strftime("%d.%m.%Y")
            lines.append(t(lang, "mentor.detailed_progress.offer_date", date=offer_date))
            lines.append("")

        # Direction and progress
        lines.append(t(lang, "mentor.detailed_progress.education_title"))
        lines.append(t(lang, "mentor.detailed_progress.direction", direction_name=detailed.direction.name))
        lines.append(t(lang, "mentor.detailed_progress.current_stage", stage_title=detailed.current_stage.title))
        started_date = detailed.progress.started_at.strftime("%d.%m.%Y")
        lines.append(t(lang, "mentor.detailed_progress.start_date", start_date=started_date))
        lines.append(t(lang, "mentor.detailed_progress.stages_completed", completed=detailed.completed_stages_count, total=detailed.total_stages_count))
        lines.append("")

        # Stages overview
        lines.append(t(lang, "mentor.detailed_progress.stages_title"))
        for stage, status, deadline in detailed.all_stages:
            if status == "completed":
                status_emoji = "✅"
                status_text = t(lang, "mentor.detailed_progress.stage_status_completed")
            elif status == "current":
                status_emoji = "📍"
                status_text = t(lang, "mentor.detailed_progress.stage_status_current")
            else:
                status_emoji = "⏳"
                status_text = t(lang, "mentor.detailed_progress.stage_status_upcoming")

            lines.append(t(lang, "mentor.detailed_progress.stage_item", emoji=status_emoji, title=stage.title, status=status_text))
            if deadline:
                date_str = deadline.strftime("%d.%m.%Y")
                lines.append(t(lang, "mentor.detailed_progress.stage_deadline", date=date_str))

        lines.append("")

        # Tasks summary
        total_tasks = sum(detailed.tasks_summary.values())
        if total_tasks > 0:
            lines.append(t(lang, "mentor.detailed_progress.tasks_title")) # This is already translated
            if detailed.tasks_summary["open"] > 0:
                lines.append(f"   " + t(lang, "mentor.detailed_progress.task_status_open", count=detailed.tasks_summary['open'])) # This is already translated
            if detailed.tasks_summary["done"] > 0:
                lines.append(f"   " + t(lang, "mentor.detailed_progress.task_status_done", count=detailed.tasks_summary['done'])) # This is already translated
            if detailed.tasks_summary["cancelled"] > 0:
                lines.append(f"   " + t(lang, "mentor.detailed_progress.task_status_cancelled", count=detailed.tasks_summary['cancelled'])) # This is already translated
            if detailed.tasks_summary["overdue"] > 0:
                lines.append(f"   " + t(lang, "mentor.detailed_progress.task_status_overdue", count=detailed.tasks_summary['overdue'])) # This is already translated
        else:
            lines.append(t(lang, "mentor.detailed_progress.tasks_none")) # This is already translated

        lines.append("")

        # Reports summary
        if detailed.recent_reports_count > 0:
            lines.append(t(lang, "mentor.detailed_progress.reports_summary", count=detailed.recent_reports_count)) # This is already translated
        else:
            lines.append(t(lang, "mentor.detailed_progress.reports_none")) # This is already translated

        # Back button
        buttons = [
            [InlineKeyboardButton(text=t(callback.from_user.language_code or "ru", "mentor.student_card.buttons.back_to_card"), callback_data=f"back_to_card:{student_id}")]
        ]

        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )

        logger.info(
            "Mentor viewed detailed progress",
            mentor_id=callback.from_user.id,
            student_id=student_id,
        )
