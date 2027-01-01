from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from .. import models as m
from ..database import utcnow
from ..deps import DB, CurrentUser, Input, Text, get_or_404, manages, paginate, scoped
from ..services import (
    audit, company, csv_response, employed_filter, local_time, person, today, tz, working_days,
)

router = APIRouter(prefix="/attendance", tags=["Attendance"])

# An entry left open longer than this is treated as a forgotten clock-out
MAX_SHIFT = timedelta(hours=16)


def hours(a: m.Attendance) -> float | None:
    return round((a.clock_out - a.clock_in).total_seconds() / 3600, 2) if a.clock_out else None


def to_dict(db, a: m.Attendance) -> dict:
    return {
        "id": a.id, "employee": person(a.employee), "date": a.date,
        "clock_in": local_time(db, a.clock_in), "clock_out": local_time(db, a.clock_out),
        "hours": hours(a), "note": a.note, "edited": a.edited_by_id is not None,
        "missing_clock_out": a.clock_out is None and utcnow() - a.clock_in > MAX_SHIFT,
    }


def open_entry(db, employee_id: int) -> m.Attendance | None:
    return db.scalar(
        select(m.Attendance)
        .where(
            m.Attendance.employee_id == employee_id,
            m.Attendance.clock_out.is_(None),
            m.Attendance.clock_in > utcnow() - MAX_SHIFT,
        )
        .order_by(m.Attendance.clock_in.desc())
        .limit(1)
    )


@router.get("/today")
def status(user: CurrentUser, db: DB):
    current = open_entry(db, user.employee_id)
    entries = db.scalars(
        select(m.Attendance)
        .where(m.Attendance.employee_id == user.employee_id, m.Attendance.date == today(db))
        .order_by(m.Attendance.clock_in)
    )
    return {
        "clocked_in": current is not None,
        "since": local_time(db, current.clock_in) if current else None,
        "entries": [to_dict(db, a) for a in entries],
    }


@router.post("/clock-in", status_code=201)
def clock_in(user: CurrentUser, db: DB):
    if open_entry(db, user.employee_id):
        raise HTTPException(409, "You are already clocked in")
    a = m.Attendance(employee_id=user.employee_id, date=today(db), clock_in=utcnow())
    db.add(a)
    db.commit()
    return to_dict(db, a)


@router.post("/clock-out")
def clock_out(user: CurrentUser, db: DB):
    a = open_entry(db, user.employee_id)
    if a is None:
        raise HTTPException(409, "You are not clocked in")
    a.clock_out = utcnow()
    db.commit()
    return to_dict(db, a)


def entries_query(db, user, scope, start, end, employee_id):
    if end < start:
        raise HTTPException(422, "End date cannot be before start date")
    query = select(m.Attendance).where(m.Attendance.date.between(start, end))
    query = scoped(db, user, query, m.Attendance.employee_id, scope)
    if employee_id:
        query = query.where(m.Attendance.employee_id == employee_id)
    return query.order_by(m.Attendance.date.desc(), m.Attendance.clock_in.desc())


@router.get("")
def list_entries(
    user: CurrentUser, db: DB, start: date, end: date,
    scope: Literal["mine", "team"] = "mine", employee_id: int | None = None,
    page: int = Query(1, ge=1), size: int = Query(31, ge=1, le=100),
):
    query = entries_query(db, user, scope, start, end, employee_id)
    return paginate(db, query, page, size, lambda a: to_dict(db, a))


@router.get("/export")
def export(
    user: CurrentUser, db: DB, start: date, end: date,
    scope: Literal["mine", "team"] = "mine", employee_id: int | None = None,
):
    rows = db.scalars(entries_query(db, user, scope, start, end, employee_id)).all()
    return csv_response(
        f"attendance-{start}-to-{end}.csv",
        ["ID", "Employee", "Date", "Clock in", "Clock out", "Hours", "Note"],
        (
            [a.employee.code, a.employee.name, a.date, local_time(db, a.clock_in),
             local_time(db, a.clock_out), hours(a), a.note]
            for a in rows
        ),
    )


def day_overview(db, user, day: date, scope: str) -> list[dict]:
    """One row per person: present, late, on leave, absent or day off."""
    c = company(db)
    is_workday = bool(working_days(db, day, day))
    people = db.scalars(
        scoped(db, user, select(m.Employee), m.Employee.id, scope)
        .where(employed_filter(db), m.Employee.hire_date <= day)
        .order_by(m.Employee.first_name)
    ).all()
    entries: dict[int, list[m.Attendance]] = {}
    for a in db.scalars(
        select(m.Attendance).where(m.Attendance.date == day).order_by(m.Attendance.clock_in)
    ):
        entries.setdefault(a.employee_id, []).append(a)
    on_leave = {
        r.employee_id: r
        for r in db.scalars(
            select(m.LeaveRequest).where(
                m.LeaveRequest.status == "approved",
                m.LeaveRequest.start_date <= day, m.LeaveRequest.end_date >= day,
            )
        )
    }
    limit = datetime.combine(day, c.work_start, tz(db)) + timedelta(minutes=c.late_grace_minutes)
    result = []
    for e in people:
        mine, leave = entries.get(e.id, []), on_leave.get(e.id)
        if mine:
            # Half-day leave may legitimately mean a later start
            late = is_workday and not leave and mine[0].clock_in > limit
            state = "late" if late else "present"
        elif leave and is_workday:
            state = "on_leave"
        elif not is_workday:
            state = "day_off"
        else:
            state = "not_in"
        result.append(
            {
                "employee": person(e), "status": state,
                "clock_in": local_time(db, mine[0].clock_in) if mine else None,
                "clock_out": local_time(db, mine[-1].clock_out) if mine else None,
                "hours": round(sum(hours(a) or 0 for a in mine), 2) if mine else None,
            }
        )
    return result


@router.get("/day")
def day(user: CurrentUser, db: DB, date: date):
    return day_overview(db, user, date, "team")


# ---------- Corrections by managers and HR ----------
class EntryIn(Input):
    employee_id: int
    date: date
    clock_in: time
    clock_out: time | None = None
    note: Text | None = None


def _apply(db, user, a: m.Attendance, data: EntryIn) -> None:
    if not manages(db, user, data.employee_id) and not (
        user.role == "admin" and data.employee_id == user.employee_id
    ):
        raise HTTPException(403, "You can only correct records for your team")
    zone = tz(db)
    start = datetime.combine(data.date, data.clock_in, zone)
    end = None
    if data.clock_out is not None:
        end = datetime.combine(data.date, data.clock_out, zone)
        if end <= start:  # shift ended after midnight
            end = datetime.combine(data.date + timedelta(1), data.clock_out, zone)
        if end - start > MAX_SHIFT:
            raise HTTPException(422, "A shift cannot be longer than 16 hours. Check the times")
    if start > utcnow() or (end and end > utcnow()):
        raise HTTPException(422, "Attendance cannot be recorded in the future")
    others = db.scalars(
        select(m.Attendance).where(
            m.Attendance.employee_id == data.employee_id,
            m.Attendance.date.between(data.date - timedelta(1), data.date + timedelta(1)),
        )
    )
    for o in others:
        if o.id != a.id and start < (o.clock_out or o.clock_in + timedelta(minutes=1)) and o.clock_in < (end or utcnow()):
            raise HTTPException(409, "This overlaps another attendance entry")
    a.employee_id, a.date, a.clock_in, a.clock_out = data.employee_id, data.date, start, end
    a.note, a.edited_by_id = data.note, user.employee_id


@router.post("", status_code=201)
def add_entry(data: EntryIn, user: CurrentUser, db: DB):
    e = get_or_404(db, m.Employee, data.employee_id)
    a = m.Attendance()
    _apply(db, user, a, data)
    db.add(a)
    audit(db, user, "attendance.create", f"Added attendance for {e.name} on {data.date}")
    db.commit()
    return to_dict(db, a)


@router.put("/{id}")
def edit_entry(id: int, data: EntryIn, user: CurrentUser, db: DB):
    a = get_or_404(db, m.Attendance, id)
    if a.employee_id != data.employee_id:
        raise HTTPException(422, "An entry cannot be moved to another employee")
    _apply(db, user, a, data)
    audit(db, user, "attendance.update", f"Corrected attendance for {a.employee.name} on {data.date}")
    db.commit()
    return to_dict(db, a)


@router.delete("/{id}", status_code=204)
def delete_entry(id: int, user: CurrentUser, db: DB):
    a = get_or_404(db, m.Attendance, id)
    if not manages(db, user, a.employee_id) and user.role != "admin":
        raise HTTPException(403, "You can only correct records for your team")
    audit(db, user, "attendance.delete", f"Deleted attendance for {a.employee.name} on {a.date}")
    db.delete(a)
    db.commit()
