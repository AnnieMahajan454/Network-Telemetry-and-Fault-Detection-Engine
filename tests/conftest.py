import os

# Must be set before anything imports app.core.config / app.db.session.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["SMTP_HOST"] = ""

from collections.abc import Callable, Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.config import Settings, get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models import Device, User  # noqa: E402
from app.models.enums import DeviceType, UserRole  # noqa: E402
from app.repositories.entities import Repositories  # noqa: E402
from app.schemas.auth import SignupRequest  # noqa: E402
from app.services.alert_engine import AlertEngineService, Thresholds  # noqa: E402
from app.services.auth_service import AuthService  # noqa: E402

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _fresh_schema() -> Iterator[None]:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def db() -> Iterator[Session]:
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def repos(db: Session) -> Repositories:
    return Repositories(db)


@pytest.fixture
def engine_service(repos: Repositories) -> AlertEngineService:
    return AlertEngineService(repos, Thresholds())


@pytest.fixture
def make_user(repos: Repositories, settings: Settings) -> Callable[..., User]:
    counter = {"n": 0}

    def _make(email: str | None = None, role: UserRole = UserRole.OPERATOR) -> User:
        counter["n"] += 1
        email = email or f"user{counter['n']}@example.com"
        return AuthService(repos, settings).signup(SignupRequest(email=email, password=PASSWORD), role=role)

    return _make


@pytest.fixture
def make_device(repos: Repositories) -> Callable[..., Device]:
    def _make(owner: User, name: str = "core-router", device_type: DeviceType = DeviceType.ROUTER, **kw) -> Device:
        device = repos.devices.add(
            Device(
                name=name, ip_address=kw.pop("ip_address", "10.0.0.1"), device_type=device_type, owner_id=owner.id, **kw
            )
        )
        repos.commit()
        return device

    return _make


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def _login(client: TestClient, email: str) -> dict[str, str]:
    tokens = client.post("/api/v1/auth/login", data={"username": email, "password": PASSWORD}).json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
def auth_headers(client: TestClient, make_user) -> Callable[..., dict[str, str]]:
    """Create a user with the given role and return Bearer headers for them."""

    def _headers(email: str | None = None, role: UserRole = UserRole.OPERATOR) -> dict[str, str]:
        user = make_user(email=email, role=role)
        return _login(client, user.email)

    return _headers


@pytest.fixture
def headers(auth_headers) -> dict[str, str]:
    return auth_headers("operator@example.com")


@pytest.fixture
def device_id(client: TestClient, headers: dict[str, str]) -> str:
    resp = client.post(
        "/api/v1/devices",
        json={"name": "edge-sw-01", "ip_address": "192.168.1.10", "device_type": "switch", "location": "DC-1"},
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()["id"]
