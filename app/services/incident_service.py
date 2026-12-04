from datetime import UTC, datetime

from app.core.exceptions import InvalidStateError, NotFoundError
from app.db.base import utcnow
from app.models import Alert, Incident, User
from app.models.enums import AlertStatus, IncidentStatus
from app.repositories.entities import Repositories
from app.schemas.common import Page
from app.schemas.monitoring import AlertOut, IncidentOut, TimelineEvent
from app.services.device_service import DeviceService


def _aware(dt: datetime) -> datetime:
    # SQLite hands timestamps back without tzinfo; everything is stored as UTC.
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


class IncidentService:
    def __init__(self, repos: Repositories):
        self.repos = repos
        self.devices = DeviceService(repos)

    def list_alerts(
        self, user: User, *, device_id: str | None, status: AlertStatus | None, page: int, size: int
    ) -> Page[AlertOut]:
        ids = [self.devices.get(user, device_id).id] if device_id else self.devices.visible_device_ids(user)
        rows, total = self.repos.alerts.search(device_ids=ids, status=status, offset=(page - 1) * size, limit=size)
        return Page[AlertOut](items=[AlertOut.model_validate(a) for a in rows], total=total, page=page, size=size)

    def list_incidents(self, user: User, *, status: IncidentStatus | None, page: int, size: int) -> Page[IncidentOut]:
        rows, total = self.repos.incidents.search(
            device_ids=self.devices.visible_device_ids(user), status=status, offset=(page - 1) * size, limit=size
        )
        return Page[IncidentOut](items=[IncidentOut.model_validate(i) for i in rows], total=total, page=page, size=size)

    def get(self, user: User, incident_id: str) -> Incident:
        incident = self.repos.incidents.get(incident_id)
        if incident is None:
            raise NotFoundError("Incident not found")
        try:
            self.devices.get(user, incident.device_id)
        except NotFoundError:
            raise NotFoundError("Incident not found") from None
        return incident

    def acknowledge(self, user: User, incident_id: str) -> Incident:
        incident = self.get(user, incident_id)
        if incident.status != IncidentStatus.OPEN:
            raise InvalidStateError(f"Cannot acknowledge an incident that is {incident.status.value}")
        incident.status = IncidentStatus.ACKNOWLEDGED
        incident.acknowledged_by = user.email
        incident.acknowledged_at = utcnow()
        self.repos.commit()
        return incident

    def resolve(self, user: User, incident_id: str) -> Incident:
        incident = self.get(user, incident_id)
        if incident.status == IncidentStatus.RESOLVED:
            raise InvalidStateError("Incident is already resolved")
        now = utcnow()
        incident.status = IncidentStatus.RESOLVED
        incident.resolved_by = user.email
        incident.resolved_at = now
        for alert in incident.alerts:
            if alert.status == AlertStatus.OPEN:
                alert.status = AlertStatus.RESOLVED
                alert.resolved_at = now
        self.repos.commit()
        return incident

    def timeline(self, user: User, incident_id: str) -> list[TimelineEvent]:
        incident = self.get(user, incident_id)
        events = [TimelineEvent(at=_aware(incident.created_at), event="incident_opened", detail=incident.title)]
        alert: Alert
        for alert in incident.alerts:
            events.append(
                TimelineEvent(
                    at=_aware(alert.created_at),
                    event="alert_raised",
                    detail=f"[{alert.severity.value}] {alert.message}",
                )
            )
            if alert.resolved_at is not None:
                events.append(
                    TimelineEvent(
                        at=_aware(alert.resolved_at),
                        event="alert_resolved",
                        detail=alert.alert_type.value,
                    )
                )
        if incident.acknowledged_at is not None:
            events.append(
                TimelineEvent(
                    at=_aware(incident.acknowledged_at),
                    event="incident_acknowledged",
                    detail=f"by {incident.acknowledged_by}",
                )
            )
        if incident.resolved_at is not None:
            events.append(
                TimelineEvent(
                    at=_aware(incident.resolved_at),
                    event="incident_resolved",
                    detail=f"by {incident.resolved_by}",
                )
            )
        return sorted(events, key=lambda e: e.at)
