from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"
    VIEWER = "viewer"


class DeviceType(StrEnum):
    ROUTER = "router"
    SWITCH = "switch"
    LINUX_SERVER = "linux_server"
    CLOUD_SERVER = "cloud_server"


SERVER_TYPES = frozenset({DeviceType.LINUX_SERVER, DeviceType.CLOUD_SERVER})


class DeviceStatus(StrEnum):
    UNKNOWN = "unknown"
    ONLINE = "online"
    DEGRADED = "degraded"
    OFFLINE = "offline"


class AlertType(StrEnum):
    DEVICE_OFFLINE = "device_offline"
    HIGH_LATENCY = "high_latency"
    PACKET_LOSS = "packet_loss"
    HIGH_CPU = "high_cpu"
    HIGH_MEMORY = "high_memory"
    HIGH_DISK = "high_disk"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return {"info": 0, "warning": 1, "critical": 2}[self.value]


class AlertStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class IncidentStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
