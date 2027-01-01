from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field
from sqlalchemy import select

from .. import models as m
from ..database import utcnow
from ..deps import (
    DB, AdminUser, CurrentUser, Input, Short, Text, can_decide, get_or_404, is_admin, manages,
    paginate, require_decide, scoped,
)
from ..services import (
    audit, employed_filter, leave_balances, month_range, notify, notify_approvers, person, today,
    working_days,
)

router = APIRouter(prefix="/leave", tags=["Leave"])

DayCount = Annotated[Decimal, Field(ge=0, le=366, max_digits=5, decimal_places=1)]


def to_dict(db, user, r: m.LeaveRequest) -> dict:
    own = r.employee_id == user.employee_id
    return {
        "id": r.id, "employee": person(r.employee), "type": r.leave_type.name,
        "leave_type_id": r.leave_type_id, "start_date": r.start_date, "end_date": r.end_date,
        "half_day": r.half_day, "days": r.days, "reason": r.reason, "status": r.status,
        "decided_by": person(r.decided_by), "decision_note": r.decision_note,
        "created_at": r.created_at,
        "can_decide": r.status == "pending" and can_decide(db, user, r.employee_id),
        "can_cancel": r.status in ("pending", "approved")
        and (is_admin(user) or own and (r.status == "pending" or r.start_date > today(db))),
    }


# ---------- Leave types ----------
class LeaveTypeIn(Input):
    name: Short = Field(min_length=1, max_length=80)
    days_per_year: DayCount | None = None
    carry_over_max: DayCount = Decimal(0)
    paid: bool = True
    active: bool = True


@router.get("/types")
def types(user: CurrentUser, db: DB):
    return [
        {"id": t.id, "name": t.name, "days_per_year": t.days_per_year,
         "carry_over_max": t.carry_over_max, "paid": t.paid, "active": t.active}
        for t in db.scalars(select(m.LeaveType).order_by(m.LeaveType.id))
    ]


def _unique_type(db, name, own_id=None):
    other = db.scalar(select(m.LeaveType).where(m.LeaveType.name == name))
    if other and other.id != own_id:
        raise HTTPException(409, "A leave type with this name already exists")


@router.post("/types", status_code=201)
def add_type(data: LeaveTypeIn, user: AdminUser, db: DB):
    _unique_type(db, data.name)
    t = m.LeaveType(**data.model_dump())
    db.add(t)
    audit(db, user, "leave_type.create", f"Added leave type {t.name}")
    db.commit()
    return {"id": t.id}


@router.put("/types/{id}")
def edit_type(id: int, data: LeaveTypeIn, user: AdminUser, db: DB):
    t = get_or_404(db, m.LeaveType, id)
    _unique_type(db, data.name, id)
    for k, v in data.model_dump().items():
        setattr(t, k, v)
    audit(db, user, "leave_type.update", f"Updated leave type {t.name}")
    db.commit()
    return {"id": id}


# ---------- Balances ----------
@router.get("/balances")
def balances(
    user: CurrentUser, db: DB, employee_id: int | None = None,
    year: int | None = Query(None, ge=2000, le=2100),
):
    target = employee_id or user.employee_id
    if target != user.employee_id and not manages(db, user, target):
        raise HTTPException(403, "You cannot see this employee's leave")
    return leave_balances(db, get_or_404(db, m.Employee, target), year or today(db).year)


class AdjustmentIn(Input):
    employee_id: int
    leave_type_id: int
    year: int = Field(ge=2000, le=2100)
    days: Annotated[Decimal, Field(ge=-366, le=366, max_digits=5, decimal_places=1)]
    reason: Text = Field(min_length=1, max_length=200)


@router.post("/adjustments", status_code=201)
def adjust(data: AdjustmentIn, user: AdminUser, db: DB):
    e = get_or_404(db, m.Employee, data.employee_id)
    t = get_or_404(db, m.LeaveType, data.leave_type_id)
    db.add(m.LeaveAdjustment(**data.model_dump()))
    audit(db, user, "leave.adjust", f"{data.days:+} days of {t.name} for {e.name} ({data.year}): {data.reason}")
    notify(db, e.id, f"HR adjusted your {t.name.lower()} balance by {data.days:+} days", "/leave")
    db.commit()
    return leave_balances(db, e, data.year)


class CarryOverIn(Input):
    from_year: int = Field(ge=2000, le=2100)


@router.post("/carry-over")
def carry_over(data: CarryOverIn, user: AdminUser, db: DB):
    """Move unused days into the next year, up to each type's limit. Safe to run again."""
    if data.from_year >= today(db).year:
        raise HTTPException(422, "Carry over is available once the year has ended")
    limits = {t.id: t.carry_over_max for t in db.scalars(select(m.LeaveType))}
    for old in db.scalars(
        select(m.LeaveAdjustment).where(
            m.LeaveAdjustment.year == data.from_year + 1, m.LeaveAdjustment.kind == "carry_over"
        )
    ).all():
        db.delete(old)
    count = 0
    for e in db.scalars(select(m.Employee).where(employed_filter(db))).all():
        for b in leave_balances(db, e, data.from_year):
            if b["remaining"] is None:
                continue
            days = min(b["remaining"], limits[b["leave_type_id"]])
            if days > 0:
                count += 1
                db.add(
                    m.LeaveAdjustment(
                        employee_id=e.id, leave_type_id=b["leave_type_id"], year=data.from_year + 1,
                        days=days, kind="carry_over", reason=f"Carried over from {data.from_year}",
                    )
                )
    audit(db, user, "leave.carry_over", f"Carried over {data.from_year} leave ({count} balances)")
    db.commit()
    return {"balances_updated": count}


# ---------- Requests ----------
class RequestIn(Input):
    leave_type_id: int
    start_date: date
    end_date: date
    half_day: bool = False
    reason: Text | None = None
    employee_id: int | None = None  # HR can record leave for someone else


def count_days(db, data) -> Decimal:
    if data.end_date < data.start_date:
        raise HTTPException(422, "End date cannot be before start date")
    if data.start_date.year != data.end_date.year:
        raise HTTPException(422, "Leave across two years needs one request per year")
    if data.half_day and data.start_date != data.end_date:
        raise HTTPException(422, "Half-day leave must start and end on the same day")
    days = len(working_days(db, data.start_date, data.end_date))
    if days == 0:
        raise HTTPException(422, "These dates are all weekends or holidays")
    return Decimal("0.5") if data.half_day else Decimal(days)


@router.get("/preview")
def preview(user: CurrentUser, db: DB, start_date: date, end_date: date, half_day: bool = False):
    data = RequestIn(leave_type_id=0, start_date=start_date, end_date=end_date, half_day=half_day)
    return {"days": count_days(db, data)}


@router.get("/requests")
def requests(
    user: CurrentUser, db: DB, scope: Literal["mine", "team"] = "mine",
    status: Literal["pending", "approved", "rejected", "cancelled"] | None = None,
    employee_id: int | None = None,
    page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
):
    query = scoped(db, user, select(m.LeaveRequest), m.LeaveRequest.employee_id, scope)
    if status:
        query = query.where(m.LeaveRequest.status == status)
    if employee_id:
        query = query.where(m.LeaveRequest.employee_id == employee_id)
    query = query.order_by(m.LeaveRequest.start_date.desc(), m.LeaveRequest.id.desc())
    return paginate(db, query, page, size, lambda r: to_dict(db, user, r))


@router.post("/requests", status_code=201)
def request_leave(data: RequestIn, user: CurrentUser, db: DB):
    target = data.employee_id or user.employee_id
    if target != user.employee_id and not is_admin(user):
        raise HTTPException(403, "Only HR can record leave for someone else")
    e = get_or_404(db, m.Employee, target)
    t = get_or_404(db, m.LeaveType, data.leave_type_id)
    if not t.active:
        raise HTTPException(422, "This leave type is no longer available")
    if data.start_date < e.hire_date or (e.termination_date and data.end_date > e.termination_date):
        raise HTTPException(422, "These dates are outside the employment period")
    days = count_days(db, data)
    clash = db.scalar(
        select(m.LeaveRequest).where(
            m.LeaveRequest.employee_id == target,
            m.LeaveRequest.status.in_(["pending", "approved"]),
            m.LeaveRequest.start_date <= data.end_date, m.LeaveRequest.end_date >= data.start_date,
        ).limit(1)
    )
    if clash:
        raise HTTPException(409, f"This overlaps {clash.status} leave from {clash.start_date:%d %b} to {clash.end_date:%d %b}")
    balance = next(b for b in leave_balances(db, e, data.start_date.year) if b["leave_type_id"] == t.id)
    if balance["remaining"] is not None and days > balance["remaining"]:
        raise HTTPException(422, f"Not enough {t.name.lower()}: {days:g} days requested, {balance['remaining']:g} left")
    r = m.LeaveRequest(**data.model_dump(exclude={"employee_id"}), employee_id=target, days=days)
    db.add(r)
    notify_approvers(db, e, f"{e.name} requested {days:g} days of {t.name.lower()}", "/leave?tab=team")
    if target != user.employee_id:
        audit(db, user, "leave.create", f"Requested {t.name} for {e.name} from {data.start_date}")
    db.commit()
    return to_dict(db, user, r)


class DecisionIn(Input):
    decision: Literal["approved", "rejected"]
    note: Text | None = None


@router.post("/requests/{id}/decision")
def decide(id: int, data: DecisionIn, user: CurrentUser, db: DB):
    r = get_or_404(db, m.LeaveRequest, id)
    require_decide(db, user, r.employee_id)
    if r.status != "pending":
        raise HTTPException(409, f"This request is already {r.status}")
    r.status, r.decision_note = data.decision, data.note
    r.decided_by_id, r.decided_at = user.employee_id, utcnow()
    notify(db, r.employee_id, f"Your leave from {r.start_date:%d %b} to {r.end_date:%d %b} was {data.decision}", "/leave")
    audit(db, user, f"leave.{data.decision}", f"{r.employee.name}: {r.leave_type.name} {r.start_date} to {r.end_date}")
    db.commit()
    db.refresh(r)
    return to_dict(db, user, r)


@router.post("/requests/{id}/cancel")
def cancel(id: int, user: CurrentUser, db: DB):
    r = get_or_404(db, m.LeaveRequest, id)
    if r.employee_id != user.employee_id and not is_admin(user):
        raise HTTPException(403, "You cannot cancel this request")
    if not to_dict(db, user, r)["can_cancel"]:
        raise HTTPException(409, "This leave can no longer be cancelled. Ask HR for help")
    was_approved, r.status = r.status == "approved", "cancelled"
    dates = f"{r.start_date:%d %b} to {r.end_date:%d %b}"
    if r.employee_id != user.employee_id:
        notify(db, r.employee_id, f"HR cancelled your leave from {dates}", "/leave")
    elif was_approved:
        notify_approvers(db, r.employee, f"{r.employee.name} cancelled leave from {dates}", "/leave?tab=team")
    audit(db, user, "leave.cancelled", f"{r.employee.name}: {r.leave_type.name} {dates}")
    db.commit()
    return to_dict(db, user, r)


@router.get("/calendar")
def leave_calendar(
    user: CurrentUser, db: DB,
    year: int = Query(ge=2000, le=2100), month: int = Query(ge=1, le=12),
):
    """Who is away. Colleagues see names and dates; the leave type is not shown."""
    first, last = month_range(year, month)
    rows = db.scalars(
        select(m.LeaveRequest).join(m.LeaveRequest.employee)
        .where(
            m.LeaveRequest.status == "approved", employed_filter(db),
            m.LeaveRequest.start_date <= last, m.LeaveRequest.end_date >= first,
        )
        .order_by(m.LeaveRequest.start_date)
    )
    return {
        "working_days": working_days(db, first, last),
        "holidays": [
            {"date": h.date, "name": h.name}
            for h in db.scalars(select(m.Holiday).where(m.Holiday.date.between(first, last)))
        ],
        "leave": [
            {"id": r.id, "employee": r.employee.name, "start_date": r.start_date,
             "end_date": r.end_date, "half_day": r.half_day}
            for r in rows
        ],
    }
