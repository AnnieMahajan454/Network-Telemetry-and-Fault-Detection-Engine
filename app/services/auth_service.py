from app.core.config import Settings
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import ACCESS, REFRESH, create_token, decode_token, hash_password, verify_password
from app.models import User
from app.models.enums import UserRole
from app.repositories.entities import Repositories
from app.schemas.auth import AccessToken, SignupRequest, TokenPair


class AuthService:
    def __init__(self, repos: Repositories, settings: Settings):
        self.repos = repos
        self.settings = settings

    def signup(self, data: SignupRequest, role: UserRole = UserRole.OPERATOR) -> User:
        if self.repos.users.get_by_email(data.email):
            raise ConflictError("A user with this email already exists")
        user = self.repos.users.add(
            User(
                email=data.email.lower(),
                hashed_password=hash_password(data.password),
                full_name=data.full_name,
                role=role,
            )
        )
        self.repos.commit()
        return user

    def authenticate(self, email: str, password: str) -> TokenPair:
        user = self.repos.users.get_by_email(email)
        if user is None or not verify_password(password, user.hashed_password):
            raise AuthenticationError("Incorrect email or password")
        if not user.is_active:
            raise AuthenticationError("User account is disabled")
        return TokenPair(
            access_token=create_token(user.id, ACCESS, self.settings),
            refresh_token=create_token(user.id, REFRESH, self.settings),
        )

    def refresh(self, refresh_token: str) -> AccessToken:
        user = self._active_user(decode_token(refresh_token, REFRESH, self.settings))
        return AccessToken(access_token=create_token(user.id, ACCESS, self.settings))

    def user_from_access_token(self, token: str) -> User:
        return self._active_user(decode_token(token, ACCESS, self.settings))

    def _active_user(self, user_id: str) -> User:
        user = self.repos.users.get(user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("User not found or disabled")
        return user
