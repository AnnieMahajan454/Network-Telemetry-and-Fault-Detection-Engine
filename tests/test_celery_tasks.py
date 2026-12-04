"""Celery tasks run synchronously via `.run()`; the network probe and SMTP are mocked."""

import pytest

from app.models.enums import DeviceStatus, DeviceType
from app.services.probe_service import HostStats, ProbeResult
from app.workers import tasks
from app.workers.celery_app import celery_app

UP = ProbeResult(is_reachable=True, latency_ms=3.0, packet_loss_pct=0.0)
DOWN = ProbeResult(is_reachable=False, latency_ms=None, packet_loss_pct=100.0)


@pytest.fixture
def probe(mocker):
    return mocker.patch("app.workers.tasks.ProbeService.probe", return_value=UP)


@pytest.fixture
def email(mocker):
    return mocker.patch("app.workers.tasks.NotificationService.send_alert_email", return_value=True)


def test_beat_schedule_runs_check_all_devices(settings):
    entry = celery_app.conf.beat_schedule["check-all-devices"]
    assert entry["task"] == "app.workers.tasks.check_all_devices"
    assert entry["schedule"] == settings.monitor_interval_seconds


def test_check_all_devices_fans_out_one_task_per_device(mocker, make_user, make_device):
    owner = make_user()
    a, b = make_device(owner, name="a"), make_device(owner, name="b")
    delay = mocker.patch.object(tasks.check_device, "delay")
    assert tasks.check_all_devices.run() == 2
    assert {call.args[0] for call in delay.call_args_list} == {a.id, b.id}


def test_check_device_records_healthy_probe(probe, email, make_user, make_device, repos):
    device = make_device(make_user())
    result = tasks.check_device.run(device.id)
    assert result["status"] == "online"
    assert result["new_alerts"] == 0
    probe.assert_called_once_with("10.0.0.1")
    email.assert_not_called()
    assert repos.metrics.latest(device.id).latency_ms == 3.0


def test_check_device_goes_offline_and_emails_once(probe, email, make_user, make_device, repos):
    probe.return_value = DOWN
    device = make_device(make_user())
    results = [tasks.check_device.run(device.id) for _ in range(4)]
    assert [r["new_alerts"] for r in results] == [0, 0, 1, 0]
    assert results[-1]["status"] == DeviceStatus.OFFLINE.value
    assert email.call_count == 1


def test_server_devices_also_report_host_stats(probe, email, mocker, make_user, make_device, repos):
    mocker.patch(
        "app.workers.tasks.ProbeService.host_stats", return_value=HostStats(cpu_pct=97, memory_pct=40, disk_pct=50)
    )
    device = make_device(make_user(), device_type=DeviceType.LINUX_SERVER)
    result = tasks.check_device.run(device.id)
    assert result["status"] == "degraded"
    assert result["emails_sent"] == 1
    assert repos.metrics.latest(device.id).cpu_pct == 97


def test_check_device_for_deleted_device_is_a_noop(probe):
    assert tasks.check_device.run("missing") is None
    probe.assert_not_called()
