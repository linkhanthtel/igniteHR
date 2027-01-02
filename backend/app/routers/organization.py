"""Departments, holidays, announcements, company settings, notifications and audit log."""
from datetime import date, time
from typing import Literal
from zoneinfo import available_timezones

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, field_validator
from sqlalchemy import func, select, update

from .. import models as m
from ..database import utcnow
from ..deps import DB, AdminUser, CurrentUser, Input, LongText, Short, Text, get_or_404, paginate
from ..services import audit, company, employed_filter, notify, person

router = APIRouter(tags=["Organization"])


# ---------- Settings ----------
class CompanyIn(Input):
    name: Short = Field(min_length=1)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    timezone: str
    work_days: list[int] = Field(min_length=1)
    work_start: time
    late_grace_minutes: int = Field(ge=0, le=240)

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, v):
        if v not in available_timezones():
            raise ValueError("Unknown timezone")
        return v

    @field_validator("work_days")
    @classmethod
    def valid_days(cls, v):
        if not set(v) <= set(range(7)):
            raise ValueError("Days must be 0 (Monday) to 6 (Sunday)")
        return sorted(set(v))


def company_dict(c: m.Company) -> dict:
    return {
        "name": c.name, "currency": c.currency, "timezone": c.timezone,
        "work_days": [int(d) for d in c.work_days.split(",")],
        "work_start": c.work_start.strftime("%H:%M"), "late_grace_minutes": c.late_grace_minutes,
    }


@router.get("/company")
def get_company(user: CurrentUser, db: DB):
    return company_dict(company(db))


@router.put("/company")
def update_company(data: CompanyIn, user: AdminUser, db: DB):
    c = company(db)
    values = data.model_dump() | {"work_days": ",".join(map(str, data.work_days))}
    for k, v in values.items():
        setattr(c, k, v)
    audit(db, user, "company.update", "Updated company settings")
    db.commit()
    return company_dict(c)


# ---------- Departments ----------
class DepartmentIn(Input):
    name: Short = Field(min_length=1)
    description: Text | None = None


@router.get("/departments")
def departments(user: CurrentUser, db: DB):
    counts = dict(
        db.execute(
            select(m.Employee.department_id, func.count()).where(employed_filter(db))
            .group_by(m.Employee.department_id)
        ).all()
    )
    return [
        {"id": d.id, "name": d.name, "description": d.description, "headcount": counts.get(d.id, 0)}
        for d in db.scalars(select(m.Department).order_by(m.Department.name))
    ]


def _unique_department(db, name, own_id=None):
    other = db.scalar(select(m.Department).where(func.lower(m.Department.name) == name.lower()))
    if other and other.id != own_id:
        raise HTTPException(409, "A department with this name already exists")


@router.post("/departments", status_code=201)
def add_department(data: DepartmentIn, user: AdminUser, db: DB):
    _unique_department(db, data.name)
    d = m.Department(**data.model_dump())
    db.add(d)
    audit(db, user, "department.create", f"Added department {d.name}")
    db.commit()
    return {"id": d.id}


@router.put("/departments/{id}")
def edit_department(id: int, data: DepartmentIn, user: AdminUser, db: DB):
    d = get_or_404(db, m.Department, id)
    _unique_department(db, data.name, id)
    d.name, d.description = data.name, data.description
    audit(db, user, "department.update", f"Updated department {d.name}")
    db.commit()
    return {"id": id}


@router.delete("/departments/{id}", status_code=204)
def delete_department(id: int, user: AdminUser, db: DB):
    d = get_or_404(db, m.Department, id)
    for model in (m.Employee, m.Job):
        if db.scalar(select(func.count()).where(model.department_id == id)):
            raise HTTPException(409, "Move its employees and jobs to another department first")
    db.delete(d)
    audit(db, user, "department.delete", f"Deleted department {d.name}")
    db.commit()


# ---------- Holidays ----------
class HolidayIn(Input):
    date: date
    name: Short = Field(min_length=1)


@router.get("/holidays")
def holidays(user: CurrentUser, db: DB, year: int = Query(ge=2000, le=2100)):
    rows = db.scalars(
        select(m.Holiday).where(m.Holiday.date.between(date(year, 1, 1), date(year, 12, 31)))
        .order_by(m.Holiday.date)
    )
    return [{"id": h.id, "date": h.date, "name": h.name} for h in rows]


@router.post("/holidays", status_code=201)
def add_holiday(data: HolidayIn, user: AdminUser, db: DB):
    if db.scalar(select(m.Holiday).where(m.Holiday.date == data.date)):
        raise HTTPException(409, "There is already a holiday on this date")
    h = m.Holiday(**data.model_dump())
    db.add(h)
    audit(db, user, "holiday.create", f"Added holiday {h.name} on {h.date}")
    db.commit()
    return {"id": h.id}


@router.delete("/holidays/{id}", status_code=204)
def delete_holiday(id: int, user: AdminUser, db: DB):
    h = get_or_404(db, m.Holiday, id)
    db.delete(h)
    audit(db, user, "holiday.delete", f"Deleted holiday {h.name} on {h.date}")
    db.commit()


# ---------- Announcements ----------
class AnnouncementIn(Input):
    title: Short = Field(min_length=1)
    body: LongText = Field(min_length=1)
    pinned: bool = False


def announcement_dict(a: m.Announcement) -> dict:
    return {
        "id": a.id, "title": a.title, "body": a.body, "pinned": a.pinned,
        "author": person(a.author), "created_at": a.created_at,
    }


@router.get("/announcements")
def announcements(user: CurrentUser, db: DB):
    rows = db.scalars(
        select(m.Announcement).order_by(m.Announcement.pinned.desc(), m.Announcement.id.desc()).limit(500)
    )
    return [announcement_dict(a) for a in rows]


@router.post("/announcements", status_code=201)
def add_announcement(data: AnnouncementIn, user: AdminUser, db: DB):
    a = m.Announcement(**data.model_dump(), author_id=user.employee_id)
    db.add(a)
    for eid in db.scalars(select(m.Employee.id).where(employed_filter(db))).all():
        if eid != user.employee_id:
            notify(db, eid, f"Announcement: {a.title}", "/announcements")
    audit(db, user, "announcement.create", f"Posted announcement {a.title}")
    db.commit()
    return {"id": a.id}


@router.put("/announcements/{id}")
def edit_announcement(id: int, data: AnnouncementIn, user: AdminUser, db: DB):
    a = get_or_404(db, m.Announcement, id)
    for k, v in data.model_dump().items():
        setattr(a, k, v)
    audit(db, user, "announcement.update", f"Edited announcement {a.title}")
    db.commit()
    return {"id": id}


@router.delete("/announcements/{id}", status_code=204)
def delete_announcement(id: int, user: AdminUser, db: DB):
    a = get_or_404(db, m.Announcement, id)
    db.delete(a)
    audit(db, user, "announcement.delete", f"Deleted announcement {a.title}")
    db.commit()


# ---------- Notifications ----------
@router.get("/notifications")
def notifications(user: CurrentUser, db: DB):
    mine = m.Notification.employee_id == user.employee_id
    rows = db.scalars(select(m.Notification).where(mine).order_by(m.Notification.id.desc()).limit(50))
    return {
        "unread": db.scalar(
            select(func.count(m.Notification.id)).where(mine, m.Notification.read_at.is_(None))
        ),
        "items": [
            {"id": n.id, "message": n.message, "link": n.link,
             "read": n.read_at is not None, "created_at": n.created_at}
            for n in rows
        ],
    }


@router.post("/notifications/read", status_code=204)
def mark_read(user: CurrentUser, db: DB, id: int | None = None):
    query = update(m.Notification).where(
        m.Notification.employee_id == user.employee_id, m.Notification.read_at.is_(None)
    )
    if id is not None:
        query = query.where(m.Notification.id == id)
    db.execute(query.values(read_at=utcnow()))
    db.commit()


# ---------- Audit log ----------
@router.get("/audit-log")
def audit_log(
    user: AdminUser, db: DB, q: str = "",
    page: int = Query(1, ge=1), size: int = Query(30, ge=1, le=100),
):
    query = select(m.AuditLog).order_by(m.AuditLog.id.desc())
    if q.strip():
        query = query.where(m.AuditLog.detail.icontains(q.strip(), autoescape=True))
    return paginate(
        db, query, page, size,
        lambda a: {"id": a.id, "created_at": a.created_at, "action": a.action,
                   "detail": a.detail, "actor": person(a.actor)},
    )


# ---------- Checklist templates ----------
class TemplateIn(Input):
    kind: Literal["onboarding", "offboarding"]
    title: str = Field(min_length=1, max_length=200)
    assignee: Literal["employee", "manager", "hr"]
    offset_days: int = Field(0, ge=-365, le=365)


@router.get("/task-templates")
def templates(user: AdminUser, db: DB):
    rows = db.scalars(
        select(m.TaskTemplate).order_by(m.TaskTemplate.kind.desc(), m.TaskTemplate.offset_days)
    )
    return [
        {"id": t.id, "kind": t.kind, "title": t.title, "assignee": t.assignee, "offset_days": t.offset_days}
        for t in rows
    ]


@router.post("/task-templates", status_code=201)
def add_template(data: TemplateIn, user: AdminUser, db: DB):
    t = m.TaskTemplate(**data.model_dump())
    db.add(t)
    db.commit()
    return {"id": t.id}


@router.put("/task-templates/{id}")
def edit_template(id: int, data: TemplateIn, user: AdminUser, db: DB):
    t = get_or_404(db, m.TaskTemplate, id)
    for k, v in data.model_dump().items():
        setattr(t, k, v)
    db.commit()
    return {"id": id}


@router.delete("/task-templates/{id}", status_code=204)
def delete_template(id: int, user: AdminUser, db: DB):
    db.delete(get_or_404(db, m.TaskTemplate, id))
    db.commit()
