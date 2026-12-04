import pytest

from app.core.exceptions import NotFoundError
from app.models.enums import DeviceStatus, DeviceType, UserRole
from app.schemas.device import DeviceCreate, DeviceSortField, DeviceUpdate, SortOrder
from app.services.device_service import DeviceService


@pytest.fixture
def service(repos):
    return DeviceService(repos)


def test_create_and_get(service, make_user):
    owner = make_user()
    device = service.create(owner, DeviceCreate(name="r1", ip_address="10.0.0.1", device_type=DeviceType.ROUTER))
    assert device.status == DeviceStatus.UNKNOWN
    assert service.get(owner, device.id).name == "r1"


def test_other_users_devices_are_invisible(service, make_user, make_device):
    alice, bob = make_user(), make_user()
    device = make_device(alice)
    with pytest.raises(NotFoundError):
        service.get(bob, device.id)
    assert service.list_devices(bob).total == 0


def test_admin_sees_every_device(service, make_user, make_device):
    make_device(make_user(), name="a")
    make_device(make_user(), name="b")
    admin = make_user(role=UserRole.ADMIN)
    assert service.list_devices(admin).total == 2
    assert len(service.visible_device_ids(admin)) == 2


def test_list_filters_sorts_and_paginates(service, make_user, make_device):
    owner = make_user()
    for name in ("charlie", "alpha", "bravo"):
        make_device(owner, name=name, device_type=DeviceType.LINUX_SERVER)
    make_device(owner, name="sw", device_type=DeviceType.SWITCH)

    servers = service.list_devices(owner, device_type=DeviceType.LINUX_SERVER, sort_by=DeviceSortField.NAME)
    assert [d.name for d in servers.items] == ["alpha", "bravo", "charlie"]

    page2 = service.list_devices(owner, page=2, size=3, sort_by=DeviceSortField.NAME, order=SortOrder.DESC)
    assert page2.total == 4
    assert [d.name for d in page2.items] == ["alpha"]

    assert service.list_devices(owner, status=DeviceStatus.OFFLINE).total == 0


def test_partial_update_only_changes_given_fields(service, make_user, make_device):
    owner = make_user()
    device = make_device(owner, location="DC-1")
    updated = service.update(owner, device.id, DeviceUpdate(name="renamed"))
    assert updated.name == "renamed"
    assert updated.location == "DC-1"


def test_delete(service, make_user, make_device):
    owner = make_user()
    device = make_device(owner)
    service.delete(owner, device.id)
    with pytest.raises(NotFoundError):
        service.get(owner, device.id)


@pytest.mark.parametrize("ip", ["10.0.0.256", "not-an-ip", ""])
def test_invalid_ip_is_rejected(ip):
    with pytest.raises(ValueError):
        DeviceCreate(name="x", ip_address=ip, device_type=DeviceType.ROUTER)
    with pytest.raises(ValueError):
        DeviceUpdate(ip_address=ip)


def test_ipv6_is_accepted_and_normalised():
    assert DeviceCreate(name="x", ip_address="2001:DB8::1", device_type=DeviceType.ROUTER).ip_address == "2001:db8::1"
