from fastapi import APIRouter, Depends, Query, Response, status

from app.core.deps import get_current_user, get_device_service, require_roles
from app.models import Device, User
from app.models.enums import DeviceStatus, DeviceType, UserRole
from app.schemas.common import Page
from app.schemas.device import DeviceCreate, DeviceOut, DeviceSortField, DeviceUpdate, SortOrder
from app.services.device_service import DeviceService

router = APIRouter(prefix="/devices", tags=["devices"])


@router.post("", response_model=DeviceOut, status_code=status.HTTP_201_CREATED)
def create_device(
    data: DeviceCreate,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    service: DeviceService = Depends(get_device_service),
) -> Device:
    return service.create(user, data)


@router.get("", response_model=Page[DeviceOut])
def list_devices(
    device_type: DeviceType | None = None,
    status: DeviceStatus | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    sort_by: DeviceSortField = DeviceSortField.CREATED_AT,
    order: SortOrder = SortOrder.ASC,
    user: User = Depends(get_current_user),
    service: DeviceService = Depends(get_device_service),
) -> Page[DeviceOut]:
    return service.list_devices(
        user, device_type=device_type, status=status, page=page, size=size, sort_by=sort_by, order=order
    )


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(
    device_id: str, user: User = Depends(get_current_user), service: DeviceService = Depends(get_device_service)
) -> Device:
    return service.get(user, device_id)


@router.patch("/{device_id}", response_model=DeviceOut)
def update_device(
    device_id: str,
    data: DeviceUpdate,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    service: DeviceService = Depends(get_device_service),
) -> Device:
    return service.update(user, device_id, data)


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(
    device_id: str,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
    service: DeviceService = Depends(get_device_service),
) -> Response:
    service.delete(user, device_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
