from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth import service
from app.core.config import settings
from app.core.db import get_db
from app.users.models import User


def same_origin(request: Request) -> None:
    """CSRF defence for cookie auth: state-changing requests must come from an allowed origin."""
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        return  # non-browser clients (tests, curl) send no Origin
    p = urlparse(origin)
    allowed = {o.strip().rstrip("/") for o in settings.cors_origins.split(",")}
    if f"{p.scheme}://{p.netloc}" not in allowed:
        raise HTTPException(403, "Request origin not allowed.")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = service.user_for_token(db, request.cookies.get(service.COOKIE))
    if not user:
        raise HTTPException(401, "Not signed in.")
    return user


def require_role(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "You do not have access to this.")
        return user
    return dep
