from app.models.enums import UserRole

DEVICES = "/api/v1/devices"


def test_crud_round_trip(client, headers, device_id):
    got = client.get(f"{DEVICES}/{device_id}", headers=headers)
    assert got.status_code == 200
    assert got.json()["status"] == "unknown"

    patched = client.patch(f"{DEVICES}/{device_id}", json={"location": "DC-2"}, headers=headers)
    assert patched.json()["location"] == "DC-2"
    assert patched.json()["name"] == "edge-sw-01"

    assert client.delete(f"{DEVICES}/{device_id}", headers=headers).status_code == 204
    assert client.get(f"{DEVICES}/{device_id}", headers=headers).status_code == 404


def test_list_pagination_filter_and_sort(client, headers):
    for i, kind in enumerate(["router", "switch", "router", "cloud_server"]):
        client.post(
            DEVICES, json={"name": f"d{i}", "ip_address": f"10.0.0.{i + 1}", "device_type": kind}, headers=headers
        )

    page = client.get(DEVICES, params={"size": 2, "page": 2, "sort_by": "name"}, headers=headers).json()
    assert page["total"] == 4
    assert [d["name"] for d in page["items"]] == ["d2", "d3"]

    routers = client.get(DEVICES, params={"device_type": "router", "order": "desc", "sort_by": "name"}, headers=headers)
    assert [d["name"] for d in routers.json()["items"]] == ["d2", "d0"]


def test_invalid_query_params_return_422(client, headers):
    assert client.get(DEVICES, params={"size": 0}, headers=headers).status_code == 422
    assert client.get(DEVICES, params={"sort_by": "password"}, headers=headers).status_code == 422


def test_invalid_ip_returns_422(client, headers):
    resp = client.post(DEVICES, json={"name": "x", "ip_address": "999.1.1.1", "device_type": "router"}, headers=headers)
    assert resp.status_code == 422


def test_users_cannot_see_each_others_devices(client, auth_headers, device_id):
    other = auth_headers("other@example.com")
    assert client.get(f"{DEVICES}/{device_id}", headers=other).status_code == 404
    assert client.get(DEVICES, headers=other).json()["total"] == 0


def test_viewer_can_read_but_not_write(client, auth_headers):
    viewer = auth_headers("viewer@example.com", role=UserRole.VIEWER)
    assert client.get(DEVICES, headers=viewer).status_code == 200
    resp = client.post(DEVICES, json={"name": "x", "ip_address": "10.0.0.9", "device_type": "router"}, headers=viewer)
    assert resp.status_code == 403
