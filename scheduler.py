"""
scheduler.py — Reads schedule from DB and auto-posts pending movies
"""

import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import database as db
import poster as p

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")

# Will be set from bot.py after Application is built
_bot_app = None

def set_app(app):
    global _bot_app
    _bot_app = app

# ── Core post action ─────────────────────────────────────────────────────────
async def _post_next():
    """Pick next pending movie and post it to channel."""
    if _bot_app is None:
        logger.warning("Bot app not set, skipping scheduled post")
        return

    movie = db.get_next_pending()
    if not movie:
        logger.info("Scheduler: No pending movies in queue")
        return

    caption = p.build_post(movie)
    channel = _bot_app.bot_data.get("channel_id")

    try:
        poster_url = movie.get("poster_url", "")
        if poster_url and poster_url != "N/A":
            await _bot_app.bot.send_photo(
                chat_id=channel,
                photo=poster_url,
                caption=caption,
                parse_mode="MarkdownV2"
            )
        else:
            await _bot_app.bot.send_message(
                chat_id=channel,
                text=caption,
                parse_mode="MarkdownV2"
            )
        db.mark_posted(movie["id"])
        logger.info(f"✅ Auto-posted: {movie['title']} ({movie['year']})")

    except Exception as e:
        logger.error(f"❌ Auto-post error [{movie['title']}]: {e}")

# ── Rebuild schedule from DB ──────────────────────────────────────────────────
def rebuild_schedule():
    """Remove all existing jobs and recreate from DB."""
    scheduler.remove_all_jobs()
    sched = db.get_schedule()
    if not sched["enabled"]:
        logger.info("Scheduler disabled")
        return

    times = sched["times"]      # e.g. ["09:00","13:00","21:00"]
    for t in times:
        try:
            hh, mm = t.split(":")
            scheduler.add_job(
                _post_next,
                CronTrigger(hour=int(hh), minute=int(mm), timezone="Asia/Kolkata"),
                id=f"post_{t}",
                replace_existing=True
            )
            logger.info(f"Scheduled post job at {t} IST")
        except Exception as e:
            logger.error(f"Bad time '{t}': {e}")

def start_scheduler(app):
    set_app(app)
    rebuild_schedule()
    scheduler.start()
    logger.info("Scheduler started ✅")
