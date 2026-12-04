"""`evaluate_metric` is pure, so it is tested directly, with no database and no mocks."""

from dataclasses import dataclass

import pytest

from app.models.enums import AlertType, DeviceStatus, Severity
from app.services.alert_engine import Thresholds, evaluate_metric

T = Thresholds()


@dataclass
class S:
    is_reachable: bool = True
    latency_ms: float | None = 10.0
    packet_loss_pct: float | None = 0.0
    cpu_pct: float | None = None
    memory_pct: float | None = None
    disk_pct: float | None = None


def test_healthy_sample_is_online_with_no_alerts():
    ev = evaluate_metric(S(), previous_failed_checks=0, t=T)
    assert ev.status == DeviceStatus.ONLINE
    assert ev.candidates == []
    assert ev.consecutive_failed_checks == 0


def test_successful_probe_resets_failed_check_counter():
    assert evaluate_metric(S(), previous_failed_checks=2, t=T).consecutive_failed_checks == 0


@pytest.mark.parametrize("previous", [0, 1])
def test_unreachable_below_offline_threshold_is_degraded_without_alert(previous):
    ev = evaluate_metric(S(is_reachable=False), previous_failed_checks=previous, t=T)
    assert ev.status == DeviceStatus.DEGRADED
    assert ev.candidates == []
    assert ev.consecutive_failed_checks == previous + 1


def test_third_missed_check_marks_device_offline_with_critical_alert():
    ev = evaluate_metric(S(is_reachable=False), previous_failed_checks=2, t=T)
    assert ev.status == DeviceStatus.OFFLINE
    assert [(c.alert_type, c.severity) for c in ev.candidates] == [(AlertType.DEVICE_OFFLINE, Severity.CRITICAL)]
    assert "3 consecutive" in ev.candidates[0].message


def test_offline_threshold_is_configurable():
    ev = evaluate_metric(S(is_reachable=False), 0, Thresholds(offline_after_missed_checks=1))
    assert ev.status == DeviceStatus.OFFLINE


def test_unreachable_sample_ignores_resource_metrics():
    ev = evaluate_metric(S(is_reachable=False, cpu_pct=100), previous_failed_checks=0, t=T)
    assert ev.candidates == []


@pytest.mark.parametrize(
    ("field", "value", "alert_type"),
    [
        ("latency_ms", 300.0, AlertType.HIGH_LATENCY),
        ("packet_loss_pct", 5.0, AlertType.PACKET_LOSS),
        ("cpu_pct", 85.0, AlertType.HIGH_CPU),
        ("memory_pct", 90.0, AlertType.HIGH_MEMORY),
        ("disk_pct", 90.0, AlertType.HIGH_DISK),
    ],
)
def test_each_threshold_triggers_at_its_limit(field, value, alert_type):
    ev = evaluate_metric(S(**{field: value}), 0, T)
    assert ev.status == DeviceStatus.DEGRADED
    assert ev.active_types == {alert_type}
    assert ev.candidates[0].severity == Severity.WARNING


@pytest.mark.parametrize(
    ("field", "value"),
    [("latency_ms", 299.9), ("packet_loss_pct", 4.9), ("cpu_pct", 84.9), ("memory_pct", 89.9), ("disk_pct", 89.9)],
)
def test_values_just_below_threshold_do_not_alert(field, value):
    assert evaluate_metric(S(**{field: value}), 0, T).candidates == []


def test_heavy_packet_loss_is_critical():
    ev = evaluate_metric(S(packet_loss_pct=50.0), 0, T)
    assert ev.candidates[0].severity == Severity.CRITICAL


def test_missing_values_are_not_treated_as_breaches():
    ev = evaluate_metric(S(latency_ms=None, packet_loss_pct=None), 0, T)
    assert ev.status == DeviceStatus.ONLINE


def test_multiple_breaches_are_all_reported():
    ev = evaluate_metric(S(latency_ms=900, cpu_pct=99, memory_pct=95, disk_pct=99), 0, T)
    assert ev.active_types == {AlertType.HIGH_LATENCY, AlertType.HIGH_CPU, AlertType.HIGH_MEMORY, AlertType.HIGH_DISK}


def test_thresholds_from_settings(settings):
    t = Thresholds.from_settings(settings)
    assert t.cpu_pct == settings.cpu_alert_threshold
    assert t.offline_after_missed_checks == settings.offline_after_missed_checks
