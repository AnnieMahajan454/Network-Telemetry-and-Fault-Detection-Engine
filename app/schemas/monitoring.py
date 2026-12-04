from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import AlertStatus, AlertType, DeviceStatus, IncidentStatus, Severity
from app.schemas.common import ORMModel


class MetricIn(BaseModel):
    """One telemetry sample, as pushed by an agent or produced by the probe."""

    is_reachable: bool
    latency_ms: float | None = Field(default=None, ge=0)
    packet_loss_pct: float | None = Field(default=None, ge=0, le=100)
    cpu_pct: float | None = Field(default=None, ge=0, le=100)
    memory_pct: float | None = Field(default=None, ge=0, le=100)
    disk_pct: float | None = Field(default=None, ge=0, le=100)
    bandwidth_mbps: float | None = Field(default=None, ge=0)


class MetricOut(ORMModel):
    id: str
    device_id: str
    is_reachable: bool
    latency_ms: float | None
    packet_loss_pct: float | None
    cpu_pct: float | None
    memory_pct: float | None
    disk_pct: float | None
    bandwidth_mbps: float | None
    collected_at: datetime


class AlertOut(ORMModel):
    id: str
    device_id: str
    incident_id: str | None
    alert_type: AlertType
    severity: Severity
    status: AlertStatus
    message: str
    created_at: datetime
    resolved_at: datetime | None


class IngestResult(BaseModel):
    metric: MetricOut
    device_status: DeviceStatus
    new_alerts: list[AlertOut]
    resolved_alerts: list[AlertOut]


class IncidentOut(ORMModel):
    id: str
    title: str
    severity: Severity
    status: IncidentStatus
    device_id: str
    opened_by: str
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    resolved_by: str | None
    resolved_at: datetime | None
    created_at: datetime


class TimelineEvent(BaseModel):
    at: datetime
    event: str
    detail: str
