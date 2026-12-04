from datetime import timedelta

import pytest

from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import ACCESS, REFRESH, create_token, decode_token, hash_password, verify_password
from app.schemas.auth import SignupRequest
from app.services.auth_service import AuthService
from tests.conftest import PASSWORD


@pytest.fixture
def auth(repos, settings):
    return AuthService(repos, settings)


def test_password_hashing_round_trip():
    hashed = hash_password("s3cret-pass")
    assert hashed != "s3cret-pass"
    assert verify_password("s3cret-pass", hashed)
    assert not verify_password("wrong", hashed)


def test_signup_lowercases_email_and_hashes_password(auth):
    user = auth.signup(SignupRequest(email="Alice@Example.com", password=PASSWORD, full_name="Alice"))
    assert user.email == "alice@example.com"
    assert user.hashed_password != PASSWORD


def test_duplicate_signup_is_rejected_case_insensitively(auth, make_user):
    make_user(email="bob@example.com")
    with pytest.raises(ConflictError):
        auth.signup(SignupRequest(email="BOB@example.com", password=PASSWORD))


def test_authenticate_returns_token_pair(auth, make_user, settings):
    user = make_user()
    pair = auth.authenticate(user.email, PASSWORD)
    assert decode_token(pair.access_token, ACCESS, settings) == user.id
    assert decode_token(pair.refresh_token, REFRESH, settings) == user.id


@pytest.mark.parametrize(("email", "password"), [("nobody@example.com", PASSWORD), ("user1@example.com", "wrong")])
def test_authenticate_rejects_bad_credentials(auth, make_user, email, password):
    make_user()
    with pytest.raises(AuthenticationError):
        auth.authenticate(email, password)


def test_disabled_user_cannot_log_in_or_refresh(auth, make_user, repos, settings):
    user = make_user()
    refresh = auth.authenticate(user.email, PASSWORD).refresh_token
    user.is_active = False
    repos.commit()
    with pytest.raises(AuthenticationError):
        auth.authenticate(user.email, PASSWORD)
    with pytest.raises(AuthenticationError):
        auth.refresh(refresh)


def test_refresh_issues_new_access_token(auth, make_user, settings):
    user = make_user()
    refresh = auth.authenticate(user.email, PASSWORD).refresh_token
    assert auth.user_from_access_token(auth.refresh(refresh).access_token).id == user.id


def test_access_token_cannot_be_used_as_refresh_token(auth, make_user):
    user = make_user()
    access = auth.authenticate(user.email, PASSWORD).access_token
    with pytest.raises(AuthenticationError, match="refresh"):
        auth.refresh(access)


def test_expired_and_garbage_tokens_are_rejected(settings):
    expired = create_token("user-id", ACCESS, settings, expires_delta=timedelta(seconds=-1))
    with pytest.raises(AuthenticationError):
        decode_token(expired, ACCESS, settings)
    with pytest.raises(AuthenticationError):
        decode_token("not-a-jwt", ACCESS, settings)


def test_token_without_subject_is_rejected(settings):
    token = create_token("", ACCESS, settings)
    with pytest.raises(AuthenticationError, match="subject"):
        decode_token(token, ACCESS, settings)


def test_token_for_deleted_user_is_rejected(auth, settings):
    with pytest.raises(AuthenticationError):
        auth.user_from_access_token(create_token("missing-user", ACCESS, settings))
