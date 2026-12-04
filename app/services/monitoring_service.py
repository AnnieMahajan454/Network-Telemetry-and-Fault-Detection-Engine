"""Telemetry ingestion: persist a sample, run the alert engine, commit.

Used by both the REST ingestion endpoint and the Celery check task, so the
alert logic is defined once.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.models import Device, Metric
from app.repositories.entities import Repositories
from app.schemas.monitoring import MetricIn
from app.services.alert_engine import AlertEngineService, ProcessResult


@dataclass
class IngestOutcome:
    metric: Metric
    result: ProcessResult


class MonitoringService:
    def __init__(self, repos: Repositories, engine: AlertEngineService):
        self.repos = repos
        self.engine = engine

    def ingest(self, device: Device, sample: MetricIn) -> IngestOutcome:
        metric = self.repos.metrics.add(Metric(device_id=device.id, **sample.model_dump()))
        result = self.engine.process_metric(device, metric)
        self.repos.commit()
        return IngestOutcome(metric=metric, result=result)

    def history(self, device: Device, *, page: int, size: int) -> tuple[Sequence[Metric], int]:
        return self.repos.metrics.history(device.id, offset=(page - 1) * size, limit=size)

    def latest(self, device: Device) -> Metric | None:
        return self.repos.metrics.latest(device.id)
