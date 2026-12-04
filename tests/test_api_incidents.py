import pytest

from app.models.enums import UserRole


@pytest.fixture
def incident_id(client, headers, device_id):
    for _ in range(3):
        client.post(f"/api/v1/monitoring/devices/{device_id}/metrics", json={"is_reachable": False}, headers=headers)
    incidents = client.get("/api/v1/incidents", params={"status": "open"}, headers=headers).json()
    assert incidents["total"] == 1
    return incidents["items"][0]["id"]


def test_incident_lifecycle_and_timeline(client, headers, incident_id):
    inc = client.get(f"/api/v1/incidents/{incident_id}", headers=headers).json()
    assert inc["severity"] == "critical"
    assert inc["opened_by"] == "alert-engine"

    acked = client.post(f"/api/v1/incidents/{incident_id}/acknowledge", headers=headers).json()
    assert acked["status"] == "acknowledged"
    assert acked["acknowledged_by"] == "operator@example.com"

    resolved = client.post(f"/api/v1/incidents/{incident_id}/resolve", headers=headers).json()
    assert resolved["status"] == "resolved"
    assert client.get("/api/v1/alerts", headers=headers).json()["total"] == 0

    events = [e["event"] for e in client.get(f"/api/v1/incidents/{incident_id}/timeline", headers=headers).json()]
    assert events[0] == "incident_opened"
    assert events[-1] == "incident_resolved"
    assert {"alert_raised", "alert_resolved", "incident_acknowledged"} <= set(events)


def test_invalid_transitions_return_409(client, headers, incident_id):
    client.post(f"/api/v1/incidents/{incident_id}/resolve", headers=headers)
    assert client.post(f"/api/v1/incidents/{incident_id}/resolve", headers=headers).status_code == 409
    assert client.post(f"/api/v1/incidents/{incident_id}/acknowledge", headers=headers).status_code == 409


def test_resolve_from_open_without_acknowledge(client, headers, incident_id):
    assert client.post(f"/api/v1/incidents/{incident_id}/resolve", headers=headers).json()["status"] == "resolved"


def test_viewer_cannot_resolve(client, auth_headers, headers, incident_id):
    viewer = auth_headers("viewer@example.com", role=UserRole.VIEWER)
    # The viewer does not own the device either, but the role check comes first.
    assert client.post(f"/api/v1/incidents/{incident_id}/resolve", headers=viewer).status_code == 403


def test_incidents_are_scoped_to_device_owner(client, auth_headers, incident_id):
    other = auth_headers("other@example.com")
    assert client.get(f"/api/v1/incidents/{incident_id}", headers=other).status_code == 404
    assert client.get("/api/v1/incidents", headers=other).json()["total"] == 0

    admin = auth_headers("admin@example.com", role=UserRole.ADMIN)
    assert client.get(f"/api/v1/incidents/{incident_id}", headers=admin).status_code == 200


def test_unknown_incident_is_404(client, headers):
    assert client.get("/api/v1/incidents/does-not-exist/timeline", headers=headers).status_code == 404
