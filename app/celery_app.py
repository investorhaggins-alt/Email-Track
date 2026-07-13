from celery import Celery
from celery.schedules import crontab

from app.config import get_settings

settings = get_settings()

celery_app = Celery("email_track", broker=settings.redis_url, backend=settings.redis_url)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
)

celery_app.conf.beat_schedule = {
    "send-due-messages": {
        "task": "app.tasks.sending.send_due_messages_task",
        "schedule": 300.0,  # every 5 minutes; per-inbox throttle governs actual pacing
    },
    "poll-inbox-replies": {
        "task": "app.tasks.tracking.poll_all_inboxes_task",
        "schedule": 180.0,  # every 3 minutes
    },
    "process-followups": {
        "task": "app.tasks.followup.process_followups_task",
        "schedule": crontab(minute=0),  # hourly
    },
}

celery_app.autodiscover_tasks(["app.tasks"])
