from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import emails, service, tokens
from app.auth.deps import current_user, same_origin
from app.auth.schemas import Credentials, UserOut
from app.core.config import settings
from app.core.db import get_db
from app.core.ratelimit import auth_limiter
from app.core.security import hash_password, verify_password
from app.mailer import service as mail
from app.profiles.models import Profile
from app.users.models import AuthSession, User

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
def register(body: Credentials, response: Response, background: BackgroundTasks, db: Session = Depends(get_db)):
    user = service.create_user(db, body.email, body.password)
    if not user:
        raise HTTPException(409, "An account with this email already exists.")
    _set_cookie(response, service.start_session(db, user))
    emails.queue_verification(db, user, background)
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


# ---------------- email verification, password reset, password change ----------------
INVALID_LINK = "This link is invalid or has expired. Please request a new one."


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=10, max_length=128)


class ChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


@router.post("/verify-email", dependencies=[Depends(same_origin), Depends(auth_limiter)])
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    user = tokens.consume_token(db, body.token, "verify_email")
    if not user:
        raise HTTPException(400, INVALID_LINK)
    user.email_verified = True
    db.commit()
    return {"verified": True}


@router.post("/resend-verification", dependencies=[Depends(same_origin), Depends(auth_limiter)])
def resend_verification(background: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.email_verified:
        raise HTTPException(409, "Your email is already verified.")
    if mail.get_sender() is None:
        raise HTTPException(503, "Email sending is not set up on this server yet.")
    if tokens.recent_token(db, user, "verify_email"):
        raise HTTPException(429, "We just sent you an email. Please wait a minute before asking again.")
    emails.queue_verification(db, user, background)
    return {"message": f"We sent a confirmation link to {user.email}."}


@router.post("/forgot-password", dependencies=[Depends(same_origin), Depends(auth_limiter)])
def forgot_password(body: ForgotIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Always answers the same way, so nobody can use this to find out which emails have accounts."""
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user and not tokens.recent_token(db, user, "reset_password"):
        emails.queue_reset(db, user, background)
    return {"message": "If an account exists for that email, we have sent a link to reset the password."}


@router.post("/reset-password", dependencies=[Depends(same_origin), Depends(auth_limiter)])
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    user = tokens.consume_token(db, body.token, "reset_password")
    if not user:
        raise HTTPException(400, INVALID_LINK)
    user.password_hash = hash_password(body.password)
    user.email_verified = True   # opening the emailed link proves control of the mailbox
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))   # sign out everywhere
    db.commit()
    return {"reset": True}


@router.post("/change-password", dependencies=[Depends(same_origin), Depends(auth_limiter)])
def change_password(body: ChangeIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(403, "Your current password is not correct.")
    user.password_hash = hash_password(body.new_password)
    keep = service._digest(request.cookies.get(service.COOKIE) or "")
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.token_hash != keep))   # other devices are signed out
    db.commit()
    return {"changed": True}
