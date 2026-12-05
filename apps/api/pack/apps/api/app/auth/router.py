from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.auth import service
from app.auth.deps import current_user, same_origin
from app.auth.schemas import Credentials, UserOut
from app.core.config import settings
from app.core.db import get_db
from app.core.ratelimit import auth_limiter
from app.profiles.models import Profile
from app.users.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(
        service.COOKIE, token, httponly=True, samesite="lax", secure=settings.secure_cookies,
        max_age=settings.session_days * 86400, path="/",
    )


def _out(db: Session, user: User) -> UserOut:
    prof = db.get(Profile, user.id)
    out = UserOut.model_validate(user)
    out.onboarding_complete = bool(prof and prof.onboarding_complete)
    return out


@router.post("/register", response_model=UserOut, status_code=201,
             dependencies=[Depends(same_origin), Depends(auth_limiter)])
def register(body: Credentials, response: Response, db: Session = Depends(get_db)):
    user = service.create_user(db, body.email, body.password)
    if not user:
        raise HTTPException(409, "An account with this email already exists.")
    _set_cookie(response, service.start_session(db, user))
    return _out(db, user)


@router.post("/login", response_model=UserOut, dependencies=[Depends(same_origin), Depends(auth_limiter)])
def login(body: Credentials, response: Response, db: Session = Depends(get_db)):
    user = service.authenticate(db, body.email, body.password)
    if not user:
        raise HTTPException(401, "Incorrect email or password.")
    _set_cookie(response, service.start_session(db, user))
    return _out(db, user)


@router.post("/logout", status_code=204, dependencies=[Depends(same_origin)])
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    service.end_session(db, request.cookies.get(service.COOKIE))
    response.delete_cookie(service.COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _out(db, user)
