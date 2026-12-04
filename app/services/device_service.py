from app.core.exceptions import NotFoundError
from app.models import Device, User
from app.models.enums import DeviceStatus, DeviceType, UserRole
from app.repositories.entities import Repositories
from app.schemas.common import Page
from app.schemas.device import DeviceCreate, DeviceOut, DeviceSortField, DeviceUpdate, SortOrder


def owner_scope(user: User) -> str | None:
    """Admins see every device; everyone else sees only the devices they own."""
    return None if user.role == UserRole.ADMIN else user.id


class DeviceService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    def create(self, owner: User, data: DeviceCreate) -> Device:
        device = self.repos.devices.add(Device(owner_id=owner.id, **data.model_dump()))
        self.repos.commit()
        return device

    def get(self, user: User, device_id: str) -> Device:
        device = self.repos.devices.get(device_id)
        scope = owner_scope(user)
        # A device the user cannot see is reported as missing, so ids are not leaked.
        if device is None or (scope is not None and device.owner_id != scope):
            raise NotFoundError("Device not found")
        return device

    def list_devices(
        self,
        user: User,
        *,
        device_type: DeviceType | None = None,
        status: DeviceStatus | None = None,
        page: int = 1,
        size: int = 20,
        sort_by: DeviceSortField = DeviceSortField.CREATED_AT,
        order: SortOrder = SortOrder.ASC,
    ) -> Page[DeviceOut]:
        rows, total = self.repos.devices.search(
            owner_id=owner_scope(user),
            device_type=device_type,
            status=status,
            sort_by=sort_by.value,
            descending=order == SortOrder.DESC,
            offset=(page - 1) * size,
            limit=size,
        )
        return Page[DeviceOut](items=[DeviceOut.model_validate(d) for d in rows], total=total, page=page, size=size)

    def visible_device_ids(self, user: User) -> list[str]:
        return self.repos.devices.ids(owner_scope(user))

    def update(self, user: User, device_id: str, data: DeviceUpdate) -> Device:
        device = self.get(user, device_id)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(device, field, value)
        self.repos.commit()
        return device

    def delete(self, user: User, device_id: str) -> None:
        self.repos.devices.delete(self.get(user, device_id))
        self.repos.commit()
