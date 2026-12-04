from datetime import datetime
from enum import StrEnum
from ipaddress import ip_address

from pydantic import BaseModel, Field, field_validator

from app.models.enums import DeviceStatus, DeviceType
from app.schemas.common import ORMModel


def _validate_ip(value: str) -> str:
    try:
        return str(ip_address(value))
    except ValueError as exc:
        raise ValueError("ip_address must be a valid IPv4 or IPv6 address") from exc


class DeviceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    ip_address: str
    device_type: DeviceType
    location: str | None = Field(default=None, max_length=255)

    @field_validator("ip_address")
    @classmethod
    def _check_ip(cls, value: str) -> str:
        return _validate_ip(value)


class DeviceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    ip_address: str | None = None
    device_type: DeviceType | None = None
    location: str | None = Field(default=None, max_length=255)

    @field_validator("ip_address")
    @classmethod
    def _check_ip(cls, value: str | None) -> str | None:
        return None if value is None else _validate_ip(value)


class DeviceOut(ORMModel):
    id: str
    name: str
    ip_address: str
    device_type: DeviceType
    status: DeviceStatus
    location: str | None
    owner_id: str
    consecutive_failed_checks: int
    created_at: datetime
    updated_at: datetime


class DeviceSortField(StrEnum):
    NAME = "name"
    CREATED_AT = "created_at"
    STATUS = "status"
    IP_ADDRESS = "ip_address"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"
