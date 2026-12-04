from fastapi import APIRouter, Depends, Query

from app.core.deps import get_current_user, get_incident_service, require_roles
from app.models import Incident, User
from app.models.enums import AlertStatus, IncidentStatus, UserRole
from app.schemas.common import Page
from app.schemas.monitoring import AlertOut, IncidentOut, TimelineEvent
from app.services.incident_service import IncidentService

alerts_router = APIRouter(prefix="/alerts", tags=["alerts"])
router = APIRouter(prefix="/incidents", tags=["incidents"])

_operator = require_roles(UserRole.ADMIN, UserRole.OPERATOR)


@alerts_router.get("", response_model=Page[AlertOut])
def list_alerts(
    device_id: str | None = None,
    status: AlertStatus | None = AlertStatus.OPEN,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    user: User = Depends(get_current_user),
    service: IncidentService = Depends(get_incident_service),
) -> Page[AlertOut]:
    """Alerts on your devices; open ones by default. Filter by `device_id`."""
    return service.list_alerts(user, device_id=device_id, status=status, page=page, size=size)


@router.get("", response_model=Page[IncidentOut])
def list_incidents(
    status: IncidentStatus | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    service: IncidentService = Depends(get_incident_service),
) -> Page[IncidentOut]:
    return service.list_incidents(user, status=status, page=page, size=size)


@router.get("/{incident_id}", response_model=IncidentOut)
def get_incident(
    incident_id: str, user: User = Depends(get_current_user), service: IncidentService = Depends(get_incident_service)
) -> Incident:
    return service.get(user, incident_id)


@router.post("/{incident_id}/acknowledge", response_model=IncidentOut)
def acknowledge_incident(
    incident_id: str, user: User = Depends(_operator), service: IncidentService = Depends(get_incident_service)
) -> Incident:
    return service.acknowledge(user, incident_id)


@router.post("/{incident_id}/resolve", response_model=IncidentOut)
def resolve_incident(
    incident_id: str, user: User = Depends(_operator), service: IncidentService = Depends(get_incident_service)
) -> Incident:
    """Resolve the incident and every alert still open in it."""
    return service.resolve(user, incident_id)


@router.get("/{incident_id}/timeline", response_model=list[TimelineEvent])
def incident_timeline(
    incident_id: str, user: User = Depends(get_current_user), service: IncidentService = Depends(get_incident_service)
) -> list[TimelineEvent]:
    return service.timeline(user, incident_id)
