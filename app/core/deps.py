"""Dependency-injection wiring: how routers get sessions, services and the current user."""

from collections.abc import Callable

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import PermissionDeniedError
from app.db.session import get_db
from app.models import User
from app.models.enums import UserRole
from app.repositories.entities import Repositories
from app.services.alert_engine import AlertEngineService, Thresholds
from app.services.auth_service import AuthService
from app.services.device_service import DeviceService
from app.services.incident_service import IncidentService
from app.services.monitoring_service import MonitoringService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def get_repos(db: Session = Depends(get_db)) -> Repositories:
    return Repositories(db)


def get_auth_service(
    repos: Repositories = Depends(get_repos), settings: Settings = Depends(get_settings)
) -> AuthService:
    return AuthService(repos, settings)


def get_device_service(repos: Repositories = Depends(get_repos)) -> DeviceService:
    return DeviceService(repos)


def get_incident_service(repos: Repositories = Depends(get_repos)) -> IncidentService:
    return IncidentService(repos)


def get_monitoring_service(
    repos: Repositories = Depends(get_repos), settings: Settings = Depends(get_settings)
) -> MonitoringService:
    return MonitoringService(repos, AlertEngineService(repos, Thresholds.from_settings(settings)))


def get_current_user(token: str = Depends(oauth2_scheme), auth: AuthService = Depends(get_auth_service)) -> User:
    return auth.user_from_access_token(token)


def require_roles(*roles: UserRole) -> Callable[[User], User]:
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise PermissionDeniedError(f"Requires role: {', '.join(r.value for r in roles)}")
        return user

    return checker
