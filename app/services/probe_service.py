"""Active checks: ICMP ping for reachability/latency/loss, psutil for host resource usage.

`ping3` needs raw-socket access (CAP_NET_RAW in Docker). Any probe error is reported as
"unreachable" rather than raised, so one bad device never breaks a check cycle.
"""

import logging
from dataclasses import dataclass

import psutil
from ping3 import ping

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProbeResult:
    is_reachable: bool
    latency_ms: float | None
    packet_loss_pct: float


@dataclass(frozen=True)
class HostStats:
    cpu_pct: float
    memory_pct: float
    disk_pct: float


class ProbeService:
    def __init__(self, count: int = 4, timeout_seconds: float = 2.0):
        self.count = max(1, count)
        self.timeout_seconds = timeout_seconds

    def probe(self, ip_address: str) -> ProbeResult:
        rtts: list[float] = []
        for _ in range(self.count):
            try:
                rtt = ping(ip_address, timeout=self.timeout_seconds, unit="ms")
            except Exception as exc:  # PermissionError without CAP_NET_RAW, OSError, ...
                logger.warning("ping failed", extra={"ip": ip_address, "error": str(exc)})
                rtt = None
            # ping3 returns None on timeout and False when the host cannot be resolved.
            if rtt not in (None, False):
                rtts.append(float(rtt))
        loss = round(100.0 * (self.count - len(rtts)) / self.count, 1)
        if not rtts:
            return ProbeResult(is_reachable=False, latency_ms=None, packet_loss_pct=100.0)
        return ProbeResult(is_reachable=True, latency_ms=round(sum(rtts) / len(rtts), 2), packet_loss_pct=loss)

    @staticmethod
    def host_stats() -> HostStats:
        """Resource usage of the host this worker runs on.

        A stand-in for a real per-host agent: see "Future Improvements" in the README.
        """
        return HostStats(
            cpu_pct=psutil.cpu_percent(interval=0.5),
            memory_pct=psutil.virtual_memory().percent,
            disk_pct=psutil.disk_usage("/").percent,
        )
