import hmac
from typing import Annotated

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.status import HTTP_401_UNAUTHORIZED, HTTP_403_FORBIDDEN

from app.core.config import get_settings

security = HTTPBearer()


def check_token(credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)]):
    """
    Function that is used to validate the token in the case that it requires it
    """
    token = credentials.credentials
    if token is None:
        raise HTTPException(status_code=HTTP_401_UNAUTHORIZED, detail="Missing auth token")
    if len(token) != 31:
        raise HTTPException(status_code=HTTP_401_UNAUTHORIZED, detail="Incorrect auth token")

    return True


def is_admin(x_admin_key: Annotated[str | None, Header()] = None) -> bool:
    """Whether the request carries the admin key. False for everybody when no key is configured."""
    expected = get_settings().APP_ADMIN_KEY
    if not expected or not x_admin_key:
        return False
    return hmac.compare_digest(x_admin_key.encode(), expected.encode())


def require_admin(admin: Annotated[bool, Depends(is_admin)]) -> None:
    """
    Protects the admin routes. `check_token` is not a protection: any 31 characters pass,
    because the public website calls the API from the visitor's browser.
    """
    if not admin:
        raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail="Admin key required")
