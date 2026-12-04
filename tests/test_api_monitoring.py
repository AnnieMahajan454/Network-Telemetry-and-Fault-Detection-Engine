def _ingest(client, headers, device_id, **sample):
    return client.post(f"/api/v1/monitoring/devices/{device_id}/metrics", json=sample, headers=headers)


def test_ingest_healthy_sample(client, headers, device_id):
    resp = _ingest(client, headers, device_id, is_reachable=True, latency_ms=4.2, packet_loss_pct=0)
    assert resp.status_code == 201
    body = resp.json()
    assert body["device_status"] == "online"
    assert body["new_alerts"] == []
    assert body["metric"]["latency_ms"] == 4.2


def test_ingest_breach_raises_alert_and_recovery_resolves_it(client, headers, device_id):
    breach = _ingest(client, headers, device_id, is_reachable=True, latency_ms=850).json()
    assert breach["device_status"] == "degraded"
    assert [a["alert_type"] for a in breach["new_alerts"]] == ["high_latency"]

    open_alerts = client.get("/api/v1/alerts", params={"device_id": device_id}, headers=headers).json()
    assert open_alerts["total"] == 1

    recovered = _ingest(client, headers, device_id, is_reachable=True, latency_ms=8).json()
    assert [a["status"] for a in recovered["resolved_alerts"]] == ["resolved"]
    assert client.get("/api/v1/alerts", params={"device_id": device_id}, headers=headers).json()["total"] == 0
    resolved = client.get("/api/v1/alerts", params={"status": "resolved"}, headers=headers).json()
    assert resolved["total"] == 1


def test_out_of_range_sample_is_rejected(client, headers, device_id):
    assert _ingest(client, headers, device_id, is_reachable=True, cpu_pct=140).status_code == 422


def test_history_and_latest(client, headers, device_id):
    latest_url = f"/api/v1/monitoring/devices/{device_id}/metrics/latest"
    assert client.get(latest_url, headers=headers).status_code == 404
    for latency in (5, 6, 7):
        _ingest(client, headers, device_id, is_reachable=True, latency_ms=latency)

    history = client.get(f"/api/v1/monitoring/devices/{device_id}/metrics", params={"size": 2}, headers=headers).json()
    assert history["total"] == 3
    assert len(history["items"]) == 2
    assert client.get(latest_url, headers=headers).status_code == 200


def test_cannot_ingest_for_someone_elses_device(client, auth_headers, device_id):
    other = auth_headers("intruder@example.com")
    assert _ingest(client, other, device_id, is_reachable=True).status_code == 404


def test_alerts_for_unknown_device_is_404(client, headers):
    assert client.get("/api/v1/alerts", params={"device_id": "nope"}, headers=headers).status_code == 404
