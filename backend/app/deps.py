"""Authentication, permissions and shared request types."""
from datetime import timedelta
from typing import Annotated

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .config import config
from .database import get_db, utcnow

COOKIE = "ignitehr_session"


# ---------- Input types ----------
class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


Name = Annotated[str, StringConstraints(min_length=1, max_length=80)]
Short = Annotated[str, StringConstraints(max_length=100)]
Text = Annotated[str, StringConstraints(max_length=300)]
LongText = Annotated[str, StringConstraints(max_length=10_000)]
Email = Annotated[
    str,
    StringConstraints(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
    AfterValidator(str.lower),
]


def _check_password(value: str) -> str:
    # bcrypt only accepts 72 bytes
    if len(value) < 10 or len(value.encode()) > 72:
        raise ValueError("Password must be 10 to 72 characters")
    return value


Password = Annotated[str, AfterValidator(_check_password)]


# ---------- Sessions ----------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    raw = password.encode()
    return len(raw) <= 72 and bcrypt.checkpw(raw, hashed.encode())


def make_token(user: m.User) -> str:
    return jwt.encode(
        {
            "sub": str(user.id),
            "v": user.token_version,
            "exp": utcnow() + timedelta(hours=config.session_hours),
        },
        config.secret_key,
        algorithm="HS256",
    )


DB = Annotated[Session, Depends(get_db)]


def session_user(request: Request, db: DB) -> m.User:
    """Any signed-in user, including one who still has a temporary password."""
    from .services import is_employed

    try:
        payload = jwt.decode(
            request.cookies.get(COOKIE, ""), config.secret_key, algorithms=["HS256"]
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Please sign in")
    user = db.get(m.User, int(payload["sub"]))
    if (
        not user
        or not user.is_active
        or user.token_version != payload["v"]
        or not is_employed(db, user.employee)
    ):
        raise HTTPException(401, "Please sign in")
    return user


def current_user(user: Annotated[m.User, Depends(session_user)]) -> m.User:
    if user.must_change_password:
        raise HTTPException(403, "Change your temporary password first")
    return user


def admin_user(user: Annotated[m.User, Depends(current_user)]) -> m.User:
    if user.role != "admin":
        raise HTTPException(403, "Only HR admins can do this")
    return user


SessionUser = Annotated[m.User, Depends(session_user)]
CurrentUser = Annotated[m.User, Depends(current_user)]
AdminUser = Annotated[m.User, Depends(admin_user)]


# ---------- Scope ----------
def is_admin(user: m.User) -> bool:
    return user.role == "admin"


def report_ids(db: Session, employee_id: int) -> set[int]:
    """Everyone below this person in the reporting line, direct or indirect."""
    found: set[int] = set()
    level = {employee_id}
    while level:
        rows = db.scalars(select(m.Employee.id).where(m.Employee.manager_id.in_(level)))
        level = set(rows) - found - {employee_id}
        found |= level
    return found


def manages(db: Session, user: m.User, employee_id: int) -> bool:
    return employee_id != user.employee_id and (
        is_admin(user) or employee_id in report_ids(db, user.employee_id)
    )


def active_admin_ids(db: Session) -> list[int]:
    from .services import today

    return list(
        db.scalars(
            select(m.User.employee_id)
            .join(m.Employee)
            .where(
                m.User.role == "admin",
                m.User.is_active,
                or_(
                    m.Employee.termination_date.is_(None),
                    m.Employee.termination_date >= today(db),
                ),
            )
        )
    )


def can_decide(db: Session, user: m.User, employee_id: int) -> bool:
    """Nobody approves their own request, unless they are the only HR admin."""
    if employee_id == user.employee_id:
        return is_admin(user) and len(active_admin_ids(db)) == 1
    return manages(db, user, employee_id)


def require_decide(db: Session, user: m.User, employee_id: int) -> None:
    if not can_decide(db, user, employee_id):
        raise HTTPException(403, "You cannot approve or change this request")


def scoped(db: Session, user: m.User, query, column, scope: str):
    """Limit a query to the user's own rows ('mine') or the people they manage ('team')."""
    if scope == "mine":
        return query.where(column == user.employee_id)
    if is_admin(user):
        return query
    return query.where(column.in_(report_ids(db, user.employee_id)))


def get_or_404(db: Session, model, id_: int):
    obj = db.get(model, id_)
    if obj is None:
        raise HTTPException(404, f"{model.__name__} not found")
    return obj


def check_exists(db: Session, model, id_: int | None, label: str) -> None:
    if id_ is not None and db.get(model, id_) is None:
        raise HTTPException(422, f"{label} does not exist")


def paginate(db: Session, query, page: int, size: int, to_dict) -> dict:
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = db.scalars(query.offset((page - 1) * size).limit(size))
    return {"items": [to_dict(r) for r in rows], "total": total, "page": page, "size": size}
