"""The per-user can_download flag must be enforced by the API, not only the UI."""
import pytest
from fastapi import HTTPException

from app.auth import require_can_download
from app.models import User


def _user(**kwargs):
    defaults = dict(username="u", email="u@example.com", is_active=True, is_admin=False, can_download=False)
    defaults.update(kwargs)
    return User(**defaults)


def test_user_without_download_permission_is_rejected():
    with pytest.raises(HTTPException) as exc:
        require_can_download(_user(can_download=False))
    assert exc.value.status_code == 403


def test_user_with_download_permission_is_allowed():
    user = _user(can_download=True)
    assert require_can_download(user) is user


def test_admin_is_always_allowed():
    admin = _user(is_admin=True, can_download=False)
    assert require_can_download(admin) is admin
