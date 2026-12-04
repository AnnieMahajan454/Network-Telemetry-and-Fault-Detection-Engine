"""Fault detection.

`evaluate_metric` is a pure function (no I/O): given one telemetry sample, the device's
running count of failed checks, and the thresholds, it decides the device status and which
alert conditions are active. `AlertEngineService` applies that decision to the database:
it opens alerts for new conditions, resolves alerts whose condition has cleared, and groups
alerts into one active incident per device.
"""

from dataclasses import dataclass, field
from typing import Protocol

from app.core.config import Settings
from app.db.base import utcnow
from app.models import Alert, Device, Incident
from app.models.enums import AlertStatus, AlertType, DeviceStatus, Severity
from app.repositories.entities import Repositories


class Sample(Protocol):
    is_reachable: bool
    latency_ms: float | None
    packet_loss_pct: float | None
    cpu_pct: float | None
    memory_pct: float | None
    disk_pct: float | None


@dataclass(frozen=True)
class Thresholds:
    cpu_pct: float = 85.0
    memory_pct: float = 90.0
    disk_pct: float = 90.0
    packet_loss_pct: float = 5.0
    packet_loss_critical_pct: float = 50.0
    latency_ms: float = 300.0
    offline_after_missed_checks: int = 3

    @classmethod
    def from_settings(cls, s: Settings) -> "Thresholds":
        return cls(
            cpu_pct=s.cpu_alert_threshold,
            memory_pct=s.memory_alert_threshold,
            disk_pct=s.disk_alert_threshold,
            packet_loss_pct=s.packet_loss_alert_threshold,
            packet_loss_critical_pct=s.packet_loss_critical_threshold,
            latency_ms=s.latency_alert_threshold_ms,
            offline_after_missed_checks=s.offline_after_missed_checks,
        )


@dataclass(frozen=True)
class AlertCandidate:
    alert_type: AlertType
    severity: Severity
    message: str


@dataclass(frozen=True)
class Evaluation:
    status: DeviceStatus
    consecutive_failed_checks: int
    candidates: list[AlertCandidate] = field(default_factory=list)

    @property
    def active_types(self) -> set[AlertType]:
        return {c.alert_type for c in self.candidates}


def evaluate_metric(sample: Sample, previous_failed_checks: int, t: Thresholds) -> Evaluation:
    if not sample.is_reachable:
        failed = previous_failed_checks + 1
        if failed >= t.offline_after_missed_checks:
            return Evaluation(
                DeviceStatus.OFFLINE,
                failed,
                [
                    AlertCandidate(
                        AlertType.DEVICE_OFFLINE,
                        Severity.CRITICAL,
                        f"Device unreachable for {failed} consecutive checks",
                    )
                ],
            )
        # Not enough missed checks yet to call it down: one lost probe is not an outage.
        return Evaluation(DeviceStatus.DEGRADED, failed)

    candidates: list[AlertCandidate] = []
    if sample.latency_ms is not None and sample.latency_ms >= t.latency_ms:
        candidates.append(
            AlertCandidate(
                AlertType.HIGH_LATENCY,
                Severity.WARNING,
                f"Latency {sample.latency_ms:.1f} ms >= {t.latency_ms:.0f} ms",
            )
        )
    if sample.packet_loss_pct is not None and sample.packet_loss_pct >= t.packet_loss_pct:
        severity = Severity.CRITICAL if sample.packet_loss_pct >= t.packet_loss_critical_pct else Severity.WARNING
        candidates.append(
            AlertCandidate(
                AlertType.PACKET_LOSS,
                severity,
                f"Packet loss {sample.packet_loss_pct:.1f}% >= {t.packet_loss_pct:.0f}%",
            )
        )
    for alert_type, label, value, limit in (
        (AlertType.HIGH_CPU, "CPU", sample.cpu_pct, t.cpu_pct),
        (AlertType.HIGH_MEMORY, "Memory", sample.memory_pct, t.memory_pct),
        (AlertType.HIGH_DISK, "Disk", sample.disk_pct, t.disk_pct),
    ):
        if value is not None and value >= limit:
            candidates.append(AlertCandidate(alert_type, Severity.WARNING, f"{label} {value:.1f}% >= {limit:.0f}%"))

    return Evaluation(DeviceStatus.DEGRADED if candidates else DeviceStatus.ONLINE, 0, candidates)


@dataclass
class ProcessResult:
    previous_status: DeviceStatus
    status: DeviceStatus
    new_alerts: list[Alert] = field(default_factory=list)
    resolved_alerts: list[Alert] = field(default_factory=list)

    @property
    def status_changed(self) -> bool:
        return self.previous_status != self.status


class AlertEngineService:
    def __init__(self, repos: Repositories, thresholds: Thresholds):
        self.repos = repos
        self.thresholds = thresholds

    def process_metric(self, device: Device, sample: Sample) -> ProcessResult:
        """Apply one sample to the device. Flushes but does not commit (the caller owns the transaction)."""
        evaluation = evaluate_metric(sample, device.consecutive_failed_checks, self.thresholds)
        result = ProcessResult(previous_status=device.status, status=evaluation.status)
        open_alerts = self.repos.alerts.open_by_type(device.id)

        for candidate in evaluation.candidates:
            if candidate.alert_type in open_alerts:
                continue  # already alerted on this condition: no duplicate alert or e-mail
            incident = self._incident_for(device, candidate)
            alert = self.repos.alerts.add(
                Alert(
                    device_id=device.id,
                    incident=incident,  # via the relationship, so incident.alerts stays in sync
                    alert_type=candidate.alert_type,
                    severity=candidate.severity,
                    message=candidate.message,
                )
            )
            result.new_alerts.append(alert)

        # Resolve cleared conditions, but only on a successful probe: an unreachable device
        # tells us nothing about its CPU or disk, so those alerts stay open.
        if sample.is_reachable:
            now = utcnow()
            for alert_type, alert in open_alerts.items():
                if alert_type not in evaluation.active_types:
                    alert.status = AlertStatus.RESOLVED
                    alert.resolved_at = now
                    result.resolved_alerts.append(alert)

        device.status = evaluation.status
        device.consecutive_failed_checks = evaluation.consecutive_failed_checks
        self.repos.db.flush()
        return result

    def _incident_for(self, device: Device, candidate: AlertCandidate) -> Incident:
        incident = self.repos.incidents.active_for_device(device.id)
        if incident is None:
            return self.repos.incidents.add(
                Incident(
                    title=f"{device.name}: {candidate.alert_type.value.replace('_', ' ')}",
                    severity=candidate.severity,
                    device_id=device.id,
                    opened_by="alert-engine",
                )
            )
        if candidate.severity.rank > Severity(incident.severity).rank:
            incident.severity = candidate.severity
        return incident
