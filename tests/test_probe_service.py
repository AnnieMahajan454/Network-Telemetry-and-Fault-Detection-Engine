from app.services.probe_service import ProbeService


def test_all_replies_means_reachable_with_mean_latency(mocker):
    mocker.patch("app.services.probe_service.ping", side_effect=[10.0, 20.0, 30.0, 40.0])
    result = ProbeService(count=4).probe("10.0.0.1")
    assert result.is_reachable
    assert result.latency_ms == 25.0
    assert result.packet_loss_pct == 0.0


def test_partial_loss(mocker):
    # None = timeout, False = host could not be resolved
    mocker.patch("app.services.probe_service.ping", side_effect=[12.0, None, False, 14.0])
    result = ProbeService(count=4).probe("10.0.0.1")
    assert result.is_reachable
    assert result.latency_ms == 13.0
    assert result.packet_loss_pct == 50.0


def test_no_replies_means_unreachable(mocker):
    mocker.patch("app.services.probe_service.ping", return_value=None)
    result = ProbeService(count=3).probe("10.0.0.1")
    assert not result.is_reachable
    assert result.latency_ms is None
    assert result.packet_loss_pct == 100.0


def test_permission_error_is_reported_as_unreachable(mocker):
    mocker.patch("app.services.probe_service.ping", side_effect=PermissionError("no CAP_NET_RAW"))
    assert not ProbeService(count=2).probe("10.0.0.1").is_reachable


def test_count_is_at_least_one():
    assert ProbeService(count=0).count == 1


def test_host_stats_reads_psutil(mocker):
    mocker.patch("app.services.probe_service.psutil.cpu_percent", return_value=12.5)
    mocker.patch("app.services.probe_service.psutil.virtual_memory", return_value=mocker.Mock(percent=40.0))
    mocker.patch("app.services.probe_service.psutil.disk_usage", return_value=mocker.Mock(percent=70.0))
    stats = ProbeService.host_stats()
    assert (stats.cpu_pct, stats.memory_pct, stats.disk_pct) == (12.5, 40.0, 70.0)
