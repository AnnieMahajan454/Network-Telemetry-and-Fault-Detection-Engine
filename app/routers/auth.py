from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.deps import get_auth_service, get_current_user
from app.models import User
from app.schemas.auth import AccessToken, RefreshRequest, SignupRequest, TokenPair, UserOut
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def signup(data: SignupRequest, auth: AuthService = Depends(get_auth_service)) -> User:
    return auth.signup(data)


@router.post("/login", response_model=TokenPair)
def login(form: OAuth2PasswordRequestForm = Depends(), auth: AuthService = Depends(get_auth_service)) -> TokenPair:
    """OAuth2 password flow: send `username` (your e-mail) and `password` as form fields."""
    return auth.authenticate(form.username, form.password)


@router.post("/refresh", response_model=AccessToken)
def refresh(data: RefreshRequest, auth: AuthService = Depends(get_auth_service)) -> AccessToken:
    return auth.refresh(data.refresh_token)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
