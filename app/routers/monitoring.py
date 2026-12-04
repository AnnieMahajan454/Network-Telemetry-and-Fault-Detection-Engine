from fastapi import APIRouter, Depends, Query, status
from fastapi.concurrency import run_in_threadpool

from app.core.deps import get_current_user, get_device_service, get_monitoring_service
from app.core.exceptions import NotFoundError
from app.models import Metric, User
from app.schemas.common import Page
from app.schemas.monitoring import AlertOut, IngestResult, MetricIn, MetricOut
from app.services.device_service import DeviceService
from app.services.monitoring_service import MonitoringService
from app.services.realtime import manager

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


@router.post("/devices/{device_id}/metrics", response_model=IngestResult, status_code=status.HTTP_201_CREATED)
async def ingest_metric(
    device_id: str,
    sample: MetricIn,
    user: User = Depends(get_current_user),
    devices: DeviceService = Depends(get_device_service),
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> IngestResult:
    """Store one telemetry sample and run the alert engine on it."""

    def _ingest() -> tuple[IngestResult, dict | None]:
        # Sync DB work runs in the threadpool so it never blocks the event loop.
        device = devices.get(user, device_id)
        outcome = monitoring.ingest(device, sample)
        result = IngestResult(
            metric=MetricOut.model_validate(outcome.metric),
            device_status=outcome.result.status,
            new_alerts=[AlertOut.model_validate(a) for a in outcome.result.new_alerts],
            resolved_alerts=[AlertOut.model_validate(a) for a in outcome.result.resolved_alerts],
        )
        event = None
        if outcome.result.status_changed:
            event = {
                "event": "device_status_changed",
                "device_id": device.id,
                "device_name": device.name,
                "previous_status": outcome.result.previous_status.value,
                "status": outcome.result.status.value,
                "at": result.metric.collected_at.isoformat(),
            }
        return result, event

    result, event = await run_in_threadpool(_ingest)
    if event is not None:
        await manager.broadcast(event)
    return result


@router.get("/devices/{device_id}/metrics", response_model=Page[MetricOut])
def metric_history(
    device_id: str,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=500),
    user: User = Depends(get_current_user),
    devices: DeviceService = Depends(get_device_service),
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> Page[MetricOut]:
    rows, total = monitoring.history(devices.get(user, device_id), page=page, size=size)
    return Page[MetricOut](items=[MetricOut.model_validate(m) for m in rows], total=total, page=page, size=size)


@router.get("/devices/{device_id}/metrics/latest", response_model=MetricOut)
def latest_metric(
    device_id: str,
    user: User = Depends(get_current_user),
    devices: DeviceService = Depends(get_device_service),
    monitoring: MonitoringService = Depends(get_monitoring_service),
) -> Metric:
    metric = monitoring.latest(devices.get(user, device_id))
    if metric is None:
        raise NotFoundError("No metrics recorded for this device yet")
    return metric
