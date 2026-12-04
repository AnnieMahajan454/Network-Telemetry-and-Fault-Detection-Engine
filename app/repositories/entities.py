"""Per-entity repositories."""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Alert, Device, Incident, Metric, User
from app.models.enums import AlertStatus, AlertType, DeviceStatus, DeviceType, IncidentStatus
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User

    def get_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(func.lower(User.email) == email.lower()))


class DeviceRepository(BaseRepository[Device]):
    model = Device

    def search(
        self,
        *,
        owner_id: str | None = None,
        device_type: DeviceType | None = None,
        status: DeviceStatus | None = None,
        sort_by: str = "created_at",
        descending: bool = False,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[Sequence[Device], int]:
        query = select(Device)
        if owner_id is not None:
            query = query.where(Device.owner_id == owner_id)
        if device_type is not None:
            query = query.where(Device.device_type == device_type)
        if status is not None:
            query = query.where(Device.status == status)
        total = self.db.scalar(select(func.count()).select_from(query.subquery())) or 0
        column = getattr(Device, sort_by)
        query = query.order_by(column.desc() if descending else column.asc(), Device.id)
        return self.db.scalars(query.offset(offset).limit(limit)).all(), total

    def ids(self, owner_id: str | None = None) -> list[str]:
        query = select(Device.id)
        if owner_id is not None:
            query = query.where(Device.owner_id == owner_id)
        return list(self.db.scalars(query).all())


class MetricRepository(BaseRepository[Metric]):
    model = Metric

    def history(self, device_id: str, *, offset: int = 0, limit: int = 100) -> tuple[Sequence[Metric], int]:
        base = select(Metric).where(Metric.device_id == device_id)
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = self.db.scalars(base.order_by(Metric.collected_at.desc()).offset(offset).limit(limit)).all()
        return rows, total

    def latest(self, device_id: str) -> Metric | None:
        return self.db.scalar(
            select(Metric).where(Metric.device_id == device_id).order_by(Metric.collected_at.desc()).limit(1)
        )


class AlertRepository(BaseRepository[Alert]):
    model = Alert

    def open_for_device(self, device_id: str) -> Sequence[Alert]:
        return self.db.scalars(
            select(Alert)
            .where(Alert.device_id == device_id, Alert.status == AlertStatus.OPEN)
            .order_by(Alert.created_at)
        ).all()

    def open_by_type(self, device_id: str) -> dict[AlertType, Alert]:
        return {alert.alert_type: alert for alert in self.open_for_device(device_id)}

    def search(
        self, *, device_ids: Sequence[str], status: AlertStatus | None, offset: int, limit: int
    ) -> tuple[Sequence[Alert], int]:
        query = select(Alert).where(Alert.device_id.in_(device_ids))
        if status is not None:
            query = query.where(Alert.status == status)
        total = self.db.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self.db.scalars(query.order_by(Alert.created_at.desc()).offset(offset).limit(limit)).all()
        return rows, total


class IncidentRepository(BaseRepository[Incident]):
    model = Incident

    def active_for_device(self, device_id: str) -> Incident | None:
        return self.db.scalar(
            select(Incident)
            .where(
                Incident.device_id == device_id,
                Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.ACKNOWLEDGED]),
            )
            .order_by(Incident.created_at.desc())
            .limit(1)
        )

    def search(
        self, *, device_ids: Sequence[str], status: IncidentStatus | None, offset: int, limit: int
    ) -> tuple[Sequence[Incident], int]:
        query = select(Incident).where(Incident.device_id.in_(device_ids))
        if status is not None:
            query = query.where(Incident.status == status)
        total = self.db.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = self.db.scalars(query.order_by(Incident.created_at.desc()).offset(offset).limit(limit)).all()
        return rows, total


class Repositories:
    """Bundle of repositories sharing one session (one unit of work)."""

    def __init__(self, db: Session):
        self.db = db
        self.users = UserRepository(db)
        self.devices = DeviceRepository(db)
        self.metrics = MetricRepository(db)
        self.alerts = AlertRepository(db)
        self.incidents = IncidentRepository(db)

    def commit(self) -> None:
        self.db.commit()
