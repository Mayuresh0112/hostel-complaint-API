import asyncio
import logging

from app.database import get_db_connection

logger = logging.getLogger(__name__)


def delete_expired_complaints(
    retention_days: int,
    only_resolved: bool = False,
) -> int:
    """Delete complaints older than ``retention_days`` days and return deleted row count."""
    if retention_days < 1:
        raise ValueError("retention_days must be at least 1")

    if only_resolved:
        query = """
            DELETE FROM complaints
            WHERE submitted_at < NOW() - INTERVAL %s DAY
              AND LOWER(TRIM(status)) = 'resolved'
        """
    else:
        query = """
            DELETE FROM complaints
            WHERE submitted_at < NOW() - INTERVAL %s DAY
        """

    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(query, (retention_days,))
            deleted_count = cursor.rowcount

    logger.info(
        "Auto-cleanup deleted %d complaint(s) older than %d day(s) (only_resolved=%s)",
        deleted_count,
        retention_days,
        only_resolved,
    )
    return deleted_count


async def run_cleanup_loop(
    stop_event: asyncio.Event,
    retention_days: int,
    interval_minutes: int,
    only_resolved: bool = False,
) -> None:
    """Run expired-complaint cleanup on startup and periodically until stopped."""
    interval_seconds = interval_minutes * 60
    logger.info(
        "Auto-cleanup scheduler started (retention=%d day(s), interval=%d min, only_resolved=%s)",
        retention_days,
        interval_minutes,
        only_resolved,
    )

    while not stop_event.is_set():
        try:
            await asyncio.to_thread(
                delete_expired_complaints,
                retention_days,
                only_resolved,
            )
        except Exception:
            logger.exception("Auto-cleanup run failed; will retry on next cycle")

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            continue

    logger.info("Auto-cleanup scheduler stopped")
