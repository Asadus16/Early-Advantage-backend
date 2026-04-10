"""Daily SAM.gov sync scheduler using APScheduler."""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.services.sam_gov_sync import run_sync

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def _daily_sync_job() -> None:
    """Job that runs daily to sync SAM.gov opportunities."""
    logger.info("Starting scheduled daily SAM.gov sync...")

    try:
        sync_log = await run_sync()
        logger.info(
            "Scheduled sync complete: status=%s fetched=%d created=%d updated=%d",
            sync_log.status.value,
            sync_log.records_fetched,
            sync_log.records_created,
            sync_log.records_updated,
        )
    except Exception:
        logger.exception("Scheduled sync failed")


def start_scheduler() -> None:
    """Start the background scheduler with a daily sync job at 6:00 AM UTC."""
    scheduler.add_job(
        _daily_sync_job,
        trigger=CronTrigger(hour=6, minute=0),
        id="daily_sam_gov_sync",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Scheduler started — daily sync at 06:00 UTC")


def stop_scheduler() -> None:
    """Shut down the scheduler gracefully."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
