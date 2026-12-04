"""Celery app + Beat schedule. Run with:

    celery -A app.workers.celery_app worker --loglevel=info
    celery -A app.workers.celery_app beat --loglevel=info
"""

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "netmon",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "check-all-devices": {
            "task": "app.workers.tasks.check_all_devices",
            "schedule": float(settings.monitor_interval_seconds),
        }
    },
)

# `celery -A app.workers.celery_app` looks for an attribute named `app` or `celery`.
app = celery_app
