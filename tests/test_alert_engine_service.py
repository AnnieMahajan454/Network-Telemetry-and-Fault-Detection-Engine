"""AlertEngineService + MonitoringService against a real (in-memory SQLite) session."""

from app.models.enums import AlertStatus, AlertType, DeviceStatus, IncidentStatus, Severity
from app.schemas.monitoring import MetricIn
from app.services.monitoring_service import MonitoringService

DOWN = MetricIn(is_reachable=False)
UP = MetricIn(is_reachable=True, latency_ms=12, packet_loss_pct=0)


def _ingest(repos, engine_service, device, sample):
    return MonitoringService(repos, engine_service).ingest(device, sample)


def test_offline_alert_opens_incident_once(repos, engine_service, make_user, make_device):
    device = make_device(make_user())
    outcomes = [_ingest(repos, engine_service, device, DOWN) for _ in range(5)]

    assert [len(o.result.new_alerts) for o in outcomes] == [0, 0, 1, 0, 0]
    assert device.status == DeviceStatus.OFFLINE
    assert device.consecutive_failed_checks == 5
    incident = repos.incidents.active_for_device(device.id)
    assert incident.severity == Severity.CRITICAL
    assert incident.status == IncidentStatus.OPEN
    assert len(repos.alerts.open_for_device(device.id)) == 1


def test_recovery_resolves_offline_alert(repos, engine_service, make_user, make_device):
    device = make_device(make_user())
    for _ in range(3):
        _ingest(repos, engine_service, device, DOWN)
    outcome = _ingest(repos, engine_service, device, UP)

    assert device.status == DeviceStatus.ONLINE
    assert [a.alert_type for a in outcome.result.resolved_alerts] == [AlertType.DEVICE_OFFLINE]
    assert outcome.result.resolved_alerts[0].resolved_at is not None
    assert repos.alerts.open_for_device(device.id) == []


def test_unreachable_probe_keeps_resource_alerts_open(repos, engine_service, make_user, make_device):
    device = make_device(make_user())
    _ingest(repos, engine_service, device, MetricIn(is_reachable=True, cpu_pct=99))
    outcome = _ingest(repos, engine_service, device, DOWN)

    assert outcome.result.resolved_alerts == []
    assert [a.alert_type for a in repos.alerts.open_for_device(device.id)] == [AlertType.HIGH_CPU]


def test_new_alerts_join_the_active_incident_and_escalate_it(repos, engine_service, make_user, make_device):
    device = make_device(make_user())
    first = _ingest(repos, engine_service, device, MetricIn(is_reachable=True, cpu_pct=99))
    second = _ingest(repos, engine_service, device, MetricIn(is_reachable=True, cpu_pct=99, packet_loss_pct=80))

    incident_ids = {first.result.new_alerts[0].incident_id, second.result.new_alerts[0].incident_id}
    assert len(incident_ids) == 1
    assert repos.incidents.get(incident_ids.pop()).severity == Severity.CRITICAL


def test_status_change_flag(repos, engine_service, make_user, make_device):
    device = make_device(make_user())
    first = _ingest(repos, engine_service, device, UP)
    second = _ingest(repos, engine_service, device, UP)
    assert first.result.status_changed  # unknown -> online
    assert not second.result.status_changed


def test_history_and_latest(repos, engine_service, make_user, make_device):
    device = make_device(make_user())
    service = MonitoringService(repos, engine_service)
    assert service.latest(device) is None
    for latency in (10, 20, 30):
        service.ingest(device, MetricIn(is_reachable=True, latency_ms=latency))
    rows, total = service.history(device, page=1, size=2)
    assert total == 3
    assert len(rows) == 2
    assert service.latest(device).latency_ms in (10, 20, 30)
    assert all(a.status == AlertStatus.OPEN for a in repos.alerts.open_for_device(device.id))
