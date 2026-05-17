"""Mentor analytics and export handlers."""

from aiogram import F, Router
from aiogram.types import BufferedInputFile, Message

from sputnik_offer_crm.db import get_session
from sputnik_offer_crm.services import (
    MentorAnalyticsService,
    MentorNotFoundError,
    MentorService,
)
from sputnik_offer_crm.i18n import t
from sputnik_offer_crm.utils.logging import get_logger

router = Router(name="mentor_analytics")
logger = get_logger(__name__)


@router.message(F.text.in_([t("ru", "mentor.menu.buttons.overall_progress"), t("en", "mentor.menu.buttons.overall_progress")]))
async def show_overall_progress(message: Message) -> None:
    """Show overall progress and export data."""
    async with get_session() as session:
        lang = message.from_user.language_code or "ru"
        mentor_service = MentorService(session)
        try:
            await mentor_service.check_mentor_access(message.from_user.id)
        except MentorNotFoundError:
            await message.answer(t(lang, "mentor_analytics.access_denied"))
            return

        analytics_service = MentorAnalyticsService(session)

        try:
            # Get summary data
            directions = await analytics_service.get_direction_summaries()
            stages = await analytics_service.get_stage_progress()
            deadlines = await analytics_service.get_all_deadlines()

            # Check if there's any data
            if not directions and not stages and not deadlines:
                await message.answer(t(lang, "mentor_analytics.no_data"))
                return

            # Build summary text
            summary_text = t(lang, "mentor_analytics.summary_title")

            if directions:
                summary_text += t(lang, "mentor_analytics.directions_summary_header")
                for d in directions:
                    summary_text += (
                        t(
                            lang, 
                            "mentor_analytics.direction_item",
                            direction_name=d.direction_name,
                            total_students=d.total_students,
                            active_students=d.active_students,
                            paused_students=d.paused_students,
                            dropped_students=d.dropped_students,
                            completed_with_offer=d.completed_with_offer
                        )
                    )

            # Count overdue deadlines
            overdue_count = sum(1 for d in deadlines if d.is_overdue)
            if deadlines:
                summary_text += t(lang, "mentor_analytics.deadlines_header")
                summary_text += t(lang, "mentor_analytics.deadlines_total", total_deadlines=len(deadlines))
                summary_text += t(lang, "mentor_analytics.deadlines_overdue", overdue_count=overdue_count)

            summary_text += t(lang, "mentor_analytics.export_in_progress")

            await message.answer(summary_text)

            # Export to CSV
            directions_csv, stages_csv, deadlines_csv = (
                await analytics_service.export_to_csv()
            )

            # Send CSV files
            await message.answer_document(
                BufferedInputFile(
                    directions_csv.encode("utf-8-sig"),
                    filename="directions_summary.csv",
                ),
                caption=t(lang, "mentor_analytics.caption_directions_summary"),
            )

            await message.answer_document(
                BufferedInputFile(
                    stages_csv.encode("utf-8-sig"),
                    filename="stages_progress.csv",
                ),
                caption=t(lang, "mentor_analytics.caption_stages_progress"),
            )

            if deadlines:
                await message.answer_document(
                    BufferedInputFile(
                        deadlines_csv.encode("utf-8-sig"),
                        filename="deadlines.csv",
                    ),
                    caption=t(lang, "mentor_analytics.caption_deadlines"),
                )

            await message.answer(t(lang, "mentor_analytics.export_success"))

        except Exception as e:
            logger.error("Error generating analytics: %s", e)
            await message.answer(t(lang, "mentor_analytics.error_generating_report"))
