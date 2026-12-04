from tests.conftest import PASSWORD

SIGNUP = "/api/v1/auth/signup"
LOGIN = "/api/v1/auth/login"


def test_signup_login_me_refresh_flow(client):
    resp = client.post(SIGNUP, json={"email": "ops@example.com", "password": PASSWORD, "full_name": "Ops"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["role"] == "operator"
    assert "hashed_password" not in body

    tokens = client.post(LOGIN, data={"username": "ops@example.com", "password": PASSWORD}).json()
    assert tokens["token_type"] == "bearer"

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.json()["email"] == "ops@example.com"

    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]


def test_duplicate_signup_returns_409(client):
    client.post(SIGNUP, json={"email": "dup@example.com", "password": PASSWORD})
    assert client.post(SIGNUP, json={"email": "dup@example.com", "password": PASSWORD}).status_code == 409


def test_signup_validation_errors_return_422(client):
    assert client.post(SIGNUP, json={"email": "not-an-email", "password": PASSWORD}).status_code == 422
    assert client.post(SIGNUP, json={"email": "a@example.com", "password": "short"}).status_code == 422


def test_wrong_password_returns_401_with_challenge(client):
    client.post(SIGNUP, json={"email": "x@example.com", "password": PASSWORD})
    resp = client.post(LOGIN, data={"username": "x@example.com", "password": "nope"})
    assert resp.status_code == 401
    assert resp.headers["WWW-Authenticate"] == "Bearer"


def test_protected_route_requires_token(client):
    assert client.get("/api/v1/devices").status_code == 401
    assert client.get("/api/v1/devices", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_refresh_token_cannot_access_api(client):
    client.post(SIGNUP, json={"email": "r@example.com", "password": PASSWORD})
    tokens = client.post(LOGIN, data={"username": "r@example.com", "password": PASSWORD}).json()
    resp = client.get("/api/v1/devices", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert resp.status_code == 401
