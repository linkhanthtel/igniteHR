from datetime import date, timedelta
from zoneinfo import available_timezones

from fastapi import APIRouter, HTTPException, Response
from pydantic import Field, field_validator
from sqlalchemy import func, select

from .. import models as m
from ..config import config
from ..database import utcnow
from ..defaults import add_defaults
from ..deps import (
    COOKIE, DB, Email, Input, Name, Password, SessionUser, Short,
    hash_password, make_token, report_ids, verify_password,
)
from ..services import audit, company, is_employed, today

router = APIRouter(prefix="/auth", tags=["Auth"])

MAX_FAILURES = 5
LOCK_MINUTES = 5
_DUMMY_HASH = hash_password("not-a-real-password")


def set_cookie(response: Response, user: m.User) -> None:
    response.set_cookie(
        COOKIE, make_token(user), max_age=config.session_hours * 3600,
        httponly=True, samesite="strict", secure=config.cookie_secure,
    )


def me_dict(db, user: m.User) -> dict:
    c, e = company(db), user.employee
    return {
        "id": e.id,
        "name": e.name,
        "email": e.work_email,
        "job_title": e.job_title,
        "role": user.role,
        "is_manager": bool(report_ids(db, e.id)),
        "must_change_password": user.must_change_password,
        "today": today(db),
        "company": {"name": c.name, "currency": c.currency, "timezone": c.timezone},
    }


@router.get("/status")
def status(db: DB):
    """Tells the login screen whether first-time setup is still needed."""
    return {"needs_setup": not db.scalar(select(func.count(m.User.id)))}


class SetupIn(Input):
    company_name: Short = Field(min_length=1)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    timezone: str
    first_name: Name
    last_name: Name
    email: Email
    password: Password

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, v):
        if v not in available_timezones():
            raise ValueError("Unknown timezone")
        return v


@router.post("/setup", status_code=201)
def setup(data: SetupIn, response: Response, db: DB):
    """Create the company and the first HR admin. Only works on an empty database."""
    if db.scalar(select(func.count(m.User.id))):
        raise HTTPException(409, "Setup has already been completed")
    # A fixed id makes a second, simultaneous setup fail instead of creating two companies
    db.add(m.Company(id=1, name=data.company_name, currency=data.currency, timezone=data.timezone))
    add_defaults(db)
    e = m.Employee(
        first_name=data.first_name, last_name=data.last_name, work_email=data.email,
        job_title="HR Administrator", hire_date=date.today(),
    )
    user = m.User(
        employee=e, role="admin", password_hash=hash_password(data.password),
        must_change_password=False, last_login=utcnow(),
    )
    db.add(user)
    db.commit()
    set_cookie(response, user)
    return me_dict(db, user)


class LoginIn(Input):
    email: Email
    password: str = Field(max_length=200)


@router.post("/login")
def login(data: LoginIn, response: Response, db: DB):
    user = db.scalar(
        select(m.User).join(m.Employee).where(m.Employee.work_email == data.email)
    )
    if user is None:
        verify_password(data.password, _DUMMY_HASH)  # same timing as a real account
        raise HTTPException(401, "Email or password is incorrect")
    if user.locked_until and user.locked_until > utcnow():
        raise HTTPException(429, "Too many attempts. Try again in a few minutes")
    if not verify_password(data.password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILURES:
            user.failed_logins = 0
            user.locked_until = utcnow() + timedelta(minutes=LOCK_MINUTES)
        db.commit()
        raise HTTPException(401, "Email or password is incorrect")
    if not user.is_active or not is_employed(db, user.employee):
        raise HTTPException(403, "This account is no longer active. Contact HR")
    user.failed_logins, user.locked_until, user.last_login = 0, None, utcnow()
    db.commit()
    set_cookie(response, user)
    return me_dict(db, user)


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user: SessionUser, db: DB):
    return me_dict(db, user)


class PasswordIn(Input):
    current_password: str = Field(max_length=200)
    new_password: Password


@router.post("/password")
def change_password(data: PasswordIn, user: SessionUser, response: Response, db: DB):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(422, "Current password is incorrect")
    if data.current_password == data.new_password:
        raise HTTPException(422, "Choose a password you have not used before")
    user.password_hash = hash_password(data.new_password)
    user.must_change_password = False
    user.token_version += 1  # signs out every other session
    audit(db, user, "password.change", "Changed own password")
    db.commit()
    set_cookie(response, user)
    return me_dict(db, user)
