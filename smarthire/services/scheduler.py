"""APScheduler jobs for a PC or a paid host (FR-12, NFR-05).

On PythonAnywhere's free tier, web apps cannot run background schedulers; use the daily
scheduled task `flask --app wsgi daily-tasks` instead (see README).
"""

import logging

logger = logging.getLogger(__name__)
_scheduler = None


def start_scheduler(app) -> None:
    global _scheduler
    if _scheduler is not None:
        return
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:
        logger.warning("APScheduler is not installed; scheduled jobs are disabled")
        return

    from .analysis import retry_pending
    from .email import send_daily_summaries

    def with_context(func):
        def run():
            with app.app_context():
                func()
        return run

    _scheduler = BackgroundScheduler(timezone=app.config["TIMEZONE"])
    _scheduler.add_job(with_context(send_daily_summaries), "cron", hour=app.config["SUMMARY_HOUR"],
                       minute=0, id="daily_summary", replace_existing=True)
    _scheduler.add_job(with_context(retry_pending), "interval", minutes=15,
                       id="retry_pending", replace_existing=True)
    _scheduler.start()
    logger.info("Scheduler started: daily summary at %02d:00 %s, retries every 15 minutes",
                app.config["SUMMARY_HOUR"], app.config["TIMEZONE"])
