"""Scheduled checks. Beat enqueues `check_all_devices`, which fans out one `check_device`
task per device so a slow or unreachable device never delays the others."""

import logging

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.enums import SERVER_TYPES
from app.repositories.entities import Repositories
from app.schemas.monitoring import MetricIn
from app.services.alert_engine import AlertEngineService, Thresholds
from app.services.monitoring_service import MonitoringService
from app.services.notification_service import NotificationService
from app.services.probe_service import ProbeService
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.check_all_devices")
def check_all_devices() -> int:
    with SessionLocal() as db:
        device_ids = Repositories(db).devices.ids()
    for device_id in device_ids:
        check_device.delay(device_id)
    logger.info("scheduled device checks", extra={"count": len(device_ids)})
    return len(device_ids)


@celery_app.task(name="app.workers.tasks.check_device")
def check_device(device_id: str) -> dict | None:
    settings = get_settings()
    probe = ProbeService(count=settings.ping_count, timeout_seconds=settings.ping_timeout_seconds)
    with SessionLocal() as db:
        repos = Repositories(db)
        device = repos.devices.get(device_id)
        if device is None:
            return None  # deleted between scheduling and running

        ping_result = probe.probe(device.ip_address)
        sample = MetricIn(
            is_reachable=ping_result.is_reachable,
            latency_ms=ping_result.latency_ms,
            packet_loss_pct=ping_result.packet_loss_pct,
        )
        if ping_result.is_reachable and device.device_type in SERVER_TYPES:
            stats = probe.host_stats()
            sample = sample.model_copy(
                update={"cpu_pct": stats.cpu_pct, "memory_pct": stats.memory_pct, "disk_pct": stats.disk_pct}
            )

        monitoring = MonitoringService(repos, AlertEngineService(repos, Thresholds.from_settings(settings)))
        outcome = monitoring.ingest(device, sample)

        notifier = NotificationService(settings)
        emailed = sum(notifier.send_alert_email(alert, device) for alert in outcome.result.new_alerts)
        return {
            "device_id": device.id,
            "status": outcome.result.status.value,
            "new_alerts": len(outcome.result.new_alerts),
            "resolved_alerts": len(outcome.result.resolved_alerts),
            "emails_sent": emailed,
        }
