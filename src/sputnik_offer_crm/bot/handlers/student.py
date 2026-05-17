"""Student handlers."""

import structlog
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from sputnik_offer_crm.bot.keyboards.student import (
    get_skip_keyboard,
    get_student_menu_keyboard,
)
from sputnik_offer_crm.bot.states import WeeklyReportStates
from sputnik_offer_crm.db.session import get_session
from sputnik_offer_crm.services import StudentService, WeeklyReportService
from sputnik_offer_crm.i18n import t

logger = structlog.get_logger()

router = Router(name="student")


@router.message(F.text.in_([t("ru", "student.menu.buttons.progress"), t("en", "student.menu.buttons.progress")]))
async def show_my_progress(message: Message) -> None:
    """Show student progress."""
    lang = message.from_user.language_code or "en"
    async with get_session() as session:
        service = StudentService(session)
        progress_info = await service.get_student_progress(message.from_user.id)

        if not progress_info:
            await message.answer(t(lang, "student.progress.not_found"))
            return

        # Check if student is active
        if not progress_info.student.is_active:
            await message.answer(t(lang, "student.common.access_denied"))
            return

        # Check if student is paused
        if progress_info.student.is_paused:
            await message.answer(t(lang, "student.common.on_pause"))
            return

        # Get completed stages count
        completed_count, total_count = await service.get_completed_stages_count(message.from_user.id)

        # Format started_at date
        started_date = progress_info.progress.started_at.strftime("%d.%m.%Y")

        lines = [t(lang, "student.progress.title")]
        lines.append(t(lang, "student.progress.direction", name=progress_info.direction.name))
        lines.append(t(lang, "student.progress.current_stage", title=progress_info.current_stage.title))
        lines.append(t(lang, "student.progress.start_date", date=started_date))
        lines.append(t(lang, "student.progress.timezone", timezone=progress_info.student.timezone))
        lines.append(t(lang, "student.progress.stages_completed", completed=completed_count, total=total_count))
        lines.append("")
        lines.append(t(lang, "student.progress.footer"))

        await message.answer("\n".join(lines))


@router.message(F.text.in_([t("ru", "student.menu.buttons.deadlines"), t("en", "student.menu.buttons.deadlines")]))
async def show_my_deadlines(message: Message) -> None:
    """Show student deadlines and stages overview."""
    lang = message.from_user.language_code or "eu"
    async with get_session() as session:
        service = StudentService(session)

        # Check if student is active
        progress_info = await service.get_student_progress(message.from_user.id)
        if not progress_info:
            await message.answer(t(lang, "student.deadlines.not_found"))
            return

        if not progress_info.student.is_active:
            await message.answer(t(lang, "student.common.access_denied"))
            return

        # Check if student is paused
        if progress_info.student.is_paused:
            await message.answer(t(lang, "student.common.on_pause"))
            return

        # Get stages overview
        stages_overview = await service.get_stages_overview(message.from_user.id)

        if not stages_overview:
            await message.answer(t(lang, "student.deadlines.stages_not_found"))
            return

        # Format stages overview
        lines = [t(lang, "student.deadlines.title")]
        lines.append(t(lang, "student.deadlines.direction", name=progress_info.direction.name))

        for stage_info in stages_overview:
            # Динамически получаем статус с фоллбэком
            stage_status = stage_info.status if stage_info.status in ("completed", "current", "upcoming") else "upcoming"
            
            lines.append(t(lang, f"student.deadlines.stage_{stage_status}", title=stage_info.stage.title))
            status_text = t(lang, f"student.deadlines.status_{stage_status}")
            lines.append(t(lang, "student.deadlines.status_label", status=status_text))

            # Show deadline if exists
            if stage_info.deadline:
                date_str = stage_info.deadline.strftime("%d.%m.%Y")
                if stage_info.is_overdue and stage_info.status != "completed":
                    lines.append(t(lang, "student.deadlines.deadline_overdue", date=date_str))
                else:
                    lines.append(t(lang, "student.deadlines.deadline_normal", date=date_str))

            lines.append("")

        await message.answer("\n".join(lines))


@router.message(F.text.in_([t("ru", "student.menu.buttons.help"), t("en", "student.menu.buttons.help")]))
async def show_help(message: Message) -> None:
    """Show help information."""
    lang = message.from_user.language_code or "eu"
    await message.answer(t(lang, "student.help.text"))


@router.message(F.text.in_([t("ru", "student.menu.buttons.send_report"), t("en", "student.menu.buttons.send_report")]))
async def start_weekly_report(message: Message, state: FSMContext) -> None:
    """Start weekly report submission flow."""
    lang = message.from_user.language_code or "eu"
    async with get_session() as session:
        service = WeeklyReportService(session)
        can_submit, error_message = await service.can_submit_report(message.from_user.id)

        if not can_submit:
            await message.answer(
                t(lang, "student.common.error_message", message=error_message),
                reply_markup=get_student_menu_keyboard(lang),
            )
            return

        # Start the flow
        await state.set_state(WeeklyReportStates.waiting_for_what_did)
        await message.answer(t(lang, "student.weekly_report.question_1"), reply_markup=ReplyKeyboardRemove())


@router.message(WeeklyReportStates.waiting_for_what_did)
async def process_what_did(message: Message, state: FSMContext) -> None:
    """Process answer to 'what did you do' question."""
    lang = message.from_user.language_code or "eu"
    if not message.text:
        await message.answer(t(lang, "student.common.invalid_input"))
        return

    # Save answer
    await state.update_data(answer_what_did=message.text)

    # Move to next question
    await state.set_state(WeeklyReportStates.waiting_for_problems_solved)
    await message.answer(t(lang, "student.weekly_report.question_2"), reply_markup=get_skip_keyboard(lang))


@router.message(WeeklyReportStates.waiting_for_problems_solved, F.text.in_([t("ru", "student.menu.buttons.skip"), t("en", "student.menu.buttons.skip")]))
async def skip_problems_solved(message: Message, state: FSMContext) -> None:
    """Skip 'problems solved' question."""
    lang = message.from_user.language_code or "eu"
    await state.update_data(answer_problems_solved=None)

    # Move to next question
    await state.set_state(WeeklyReportStates.waiting_for_problems_unsolved)
    await message.answer(t(lang, "student.weekly_report.question_3"), reply_markup=get_skip_keyboard(lang))


@router.message(WeeklyReportStates.waiting_for_problems_solved)
async def process_problems_solved(message: Message, state: FSMContext) -> None:
    """Process answer to 'problems solved' question."""
    lang = message.from_user.language_code or "eu"
    if not message.text:
        await message.answer(t(lang, "student.common.invalid_input"))
        return

    # Save answer
    await state.update_data(answer_problems_solved=message.text)

    # Move to next question
    await state.set_state(WeeklyReportStates.waiting_for_problems_unsolved)
    await message.answer(t(lang, "student.weekly_report.question_3"), reply_markup=get_skip_keyboard(lang))


@router.message(WeeklyReportStates.waiting_for_problems_unsolved, F.text.in_([t("ru", "student.menu.buttons.skip"), t("en", "student.menu.buttons.skip")]))
async def skip_problems_unsolved(message: Message, state: FSMContext) -> None:
    """Skip 'problems unsolved' question and submit report."""
    await state.update_data(answer_problems_unsolved=None)
    await submit_weekly_report(message, state)


@router.message(WeeklyReportStates.waiting_for_problems_unsolved)
async def process_problems_unsolved(message: Message, state: FSMContext) -> None:
    """Process answer to 'problems unsolved' question and submit report."""
    lang = message.from_user.language_code or "eu"
    if not message.text:
        await message.answer(t(lang, "student.common.invalid_input"))
        return

    # Save answer
    await state.update_data(answer_problems_unsolved=message.text)
    await submit_weekly_report(message, state)


async def submit_weekly_report(message: Message, state: FSMContext) -> None:
    """Submit the weekly report."""
    lang = message.from_user.language_code or "eu"
    data = await state.get_data()

    async with get_session() as session:
        service = WeeklyReportService(session)

        try:
            report = await service.submit_report(
                telegram_id=message.from_user.id,
                answer_what_did=data["answer_what_did"],
                answer_problems_solved=data.get("answer_problems_solved"),
                answer_problems_unsolved=data.get("answer_problems_unsolved"),
            )
            await session.commit()

            week_str = report.week_start_date.strftime("%d.%m.%Y")
            await message.answer(
                t(lang, "student.weekly_report.success", date=week_str),
                reply_markup=get_student_menu_keyboard(lang),
            )

            logger.info(
                "Weekly report submitted",
                student_id=report.student_id,
                week_start=report.week_start_date,
            )

        except ValueError as e:
            logger.error("Failed to submit weekly report", error=str(e))
            await message.answer(
                t(lang, "student.weekly_report.error_submit", error=str(e)),
                reply_markup=get_student_menu_keyboard(lang),
            )
        except Exception as e:
            logger.error("Unexpected error submitting weekly report", error=str(e), exc_info=True)
            await message.answer(
                t(lang, "student.weekly_report.error_unexpected"),
                reply_markup=get_student_menu_keyboard(lang),
            )
        finally:
            await state.clear()


@router.message(F.text.in_([t("ru", "student.menu.buttons.tasks"), t("en", "student.menu.buttons.tasks")]))
async def handle_my_tasks(message: Message) -> None:
    """Handle student tasks view request."""
    lang = message.from_user.language_code or "eu"
    async with get_session() as session:
        from sputnik_offer_crm.services.student_task import (
            StudentAccessDeniedError,
            StudentNotFoundError,
            StudentTaskService,
        )

        service = StudentTaskService(session)
        try:
            tasks = await service.get_student_tasks_by_telegram_id(message.from_user.id)

            if not tasks:
                await message.answer(
                    t(lang, "student.tasks.empty"),
                    reply_markup=get_student_menu_keyboard(lang),
                )
                return

            # Build tasks list with inline buttons for open tasks
            lines = [t(lang, "student.tasks.title")]
            buttons = []

            for i, task in enumerate(tasks, 1):
                lines.append(t(lang, "student.tasks.task_item", idx=i, title=task.title))

                # Динамически получаем статус с фоллбэком
                task_status = task.status if task.status in ("done", "cancelled", "overdue", "open") else "open"
                
                status_text = t(lang, f"student.tasks.status_{task_status}")
                lines.append(t(lang, "student.tasks.status_label", text=status_text))

                if task.deadline:
                    deadline_str = task.deadline.strftime("%d.%m.%Y")
                    lines.append(t(lang, "student.tasks.deadline", date=deadline_str))

                if task.description:
                    # Truncate long descriptions
                    desc = task.description
                    if len(desc) > 100:
                        desc = desc[:100] + "..."
                    lines.append(t(lang, "student.tasks.description", text=desc))

                # Add complete button for open tasks
                if task.status == "open":
                    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
                    buttons.append([
                        InlineKeyboardButton(
                            text=t(lang, "student.tasks.button_complete", idx=i),
                            callback_data=f"complete_task:{task.id}"
                        )
                    ])

                lines.append("")

            # Create keyboard if there are buttons
            keyboard = None
            if buttons:
                from aiogram.types import InlineKeyboardMarkup
                keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

            await message.answer(
                "\n".join(lines),
                reply_markup=keyboard,
            )

            logger.info(
                "Student viewed tasks",
                student_id=message.from_user.id,
                tasks_count=len(tasks),
            )

        except StudentNotFoundError:
            await message.answer(
                t(lang, "student.common.error_not_found"),
                reply_markup=get_student_menu_keyboard(lang),
            )
        except StudentAccessDeniedError as e:
            await message.answer(
                t(lang, "student.common.info_message", message=str(e)),
                reply_markup=get_student_menu_keyboard(lang),
            )
        except Exception as e:
            logger.error("Failed to get student tasks", error=str(e), exc_info=True)
            await message.answer(
                t(lang, "student.tasks.error_load"),
                reply_markup=get_student_menu_keyboard(lang),
            )


@router.callback_query(F.data.startswith("complete_task:"))
async def handle_complete_task(callback: CallbackQuery) -> None:
    """Handle task completion by student."""
    lang = callback.from_user.language_code or "eu"
    await callback.answer()

    task_id = int(callback.data.split(":", 1)[1])

    async with get_session() as session:
        from sputnik_offer_crm.services.student_task import (
            StudentTaskService,
            TaskNotFoundError,
            TaskAlreadyCompletedError,
            InvalidTaskTransitionError,
        )

        service = StudentTaskService(session)
        try:
            task = await service.complete_task(task_id, callback.from_user.id)

            await callback.message.edit_text(t(lang, "student.tasks.success_complete", title=task.title))

            logger.info(
                "Student completed task",
                student_id=callback.from_user.id,
                task_id=task_id,
            )

        except TaskNotFoundError:
            await callback.message.edit_text(t(lang, "student.tasks.error_not_found"))
        except TaskAlreadyCompletedError:
            await callback.message.edit_text(t(lang, "student.tasks.error_already_done"))
        except InvalidTaskTransitionError:
            await callback.message.edit_text(t(lang, "student.tasks.error_invalid_transition"))
        except Exception as e:
            logger.error("Failed to complete task", error=str(e), exc_info=True)
            await callback.message.edit_text(t(lang, "student.tasks.error_generic"))
