"""Home page data and HR reports."""
from datetime import date, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from .. import models as m
from ..deps import DB, AdminUser, CurrentUser, is_admin, report_ids, scoped
from ..services import csv_response, employed_filter, leave_balances, today, working_days
from .attendance import day_overview
from .employees import headcount_by_department
from .organization import announcement_dict
from .payroll import cost_by_month

router = APIRouter(tags=["Reports"])


def next_occurrence(day: date, now: date) -> date:
    """Next anniversary of a date; 29 February falls on 1 March in ordinary years."""
    for year in (now.year, now.year + 1):
        try:
            d = day.replace(year=year)
        except ValueError:
            d = date(year, 3, 1)
        if d >= now:
            return d
    raise AssertionError("unreachable")


@router.get("/dashboard")
def dashboard(user: CurrentUser, db: DB):
    now, e = today(db), user.employee
    data = {
        "balances": leave_balances(db, e, now.year),
        "open_tasks": db.scalar(
            select(func.count(m.Task.id)).where(
                m.Task.done_at.is_(None),
                or_(m.Task.assignee_id == e.id, m.Task.assignee_id.is_(None))
                if is_admin(user) else m.Task.assignee_id == e.id,
            )
        ),
        "announcements": [
            announcement_dict(a)
            for a in db.scalars(
                select(m.Announcement)
                .order_by(m.Announcement.pinned.desc(), m.Announcement.id.desc()).limit(3)
            )
        ],
        "holidays": [
            {"date": h.date, "name": h.name}
            for h in db.scalars(
                select(m.Holiday).where(m.Holiday.date >= now).order_by(m.Holiday.date).limit(4)
            )
        ],
    }
    events = []
    for p in db.scalars(select(m.Employee).where(employed_filter(db))):
        if p.date_of_birth and (d := next_occurrence(p.date_of_birth, now)) <= now + timedelta(30):
            events.append({"date": d, "name": p.name, "what": "Birthday"})
        if p.hire_date > now:
            if p.hire_date <= now + timedelta(30):
                events.append({"date": p.hire_date, "name": p.name, "what": "First day"})
        elif (d := next_occurrence(p.hire_date, now)) <= now + timedelta(30) and d.year > p.hire_date.year:
            years = d.year - p.hire_date.year
            events.append({"date": d, "name": p.name, "what": f"{years} year{'s' if years > 1 else ''} at the company"})
    data["events"] = sorted(events, key=lambda x: x["date"])[:8]

    if is_admin(user) or report_ids(db, e.id):
        team = day_overview(db, user, now, "team")
        counts: dict[str, int] = {}
        for row in team:
            counts[row["status"]] = counts.get(row["status"], 0) + 1

        def pending(model):
            query = select(func.count(model.id)).where(model.status == "pending", model.employee_id != e.id)
            return db.scalar(scoped(db, user, query, model.employee_id, "team"))

        data["team"] = {
            "headcount": len(team), "attendance": counts,
            "pending_leave": pending(m.LeaveRequest), "pending_expenses": pending(m.Expense),
        }
    if is_admin(user):
        data["open_jobs"] = db.scalar(select(func.count(m.Job.id)).where(m.Job.status == "open"))
        data["departments"] = headcount_by_department(db)
        data["expiring_documents"] = [
            {"id": d.id, "title": d.title, "expires_on": d.expires_on,
             "employee": d.employee.name if d.employee else None, "employee_id": d.employee_id}
            for d in db.scalars(
                select(m.Document).where(m.Document.expires_on <= now + timedelta(60))
                .order_by(m.Document.expires_on).limit(5)
            )
        ]
    return data


@router.get("/reports")
def reports(user: AdminUser, db: DB, year: int = Query(ge=2000, le=2100)):
    now = today(db)
    first, last = date(year, 1, 1), date(year, 12, 31)
    people = db.scalars(select(m.Employee)).all()

    def headcount_on(day: date) -> int:
        return sum(
            p.hire_date <= day and (p.termination_date is None or p.termination_date >= day)
            for p in people
        )

    joined = [p for p in people if first <= p.hire_date <= last]
    left = [p for p in people if p.termination_date and first <= p.termination_date <= last]
    end = max(first, min(last, now))
    average = (headcount_on(first) + headcount_on(end)) / 2
    types: dict[str, int] = {}
    for p in people:
        if p.termination_date is None or p.termination_date >= now:
            types[p.employment_type] = types.get(p.employment_type, 0) + 1

    leave = db.execute(
        select(m.LeaveType.name, func.sum(m.LeaveRequest.days)).join(m.LeaveRequest)
        .where(m.LeaveRequest.status == "approved", m.LeaveRequest.start_date.between(first, last))
        .group_by(m.LeaveType.name).order_by(func.sum(m.LeaveRequest.days).desc())
    )
    expenses = db.execute(
        select(m.Expense.category, func.sum(m.Expense.amount))
        .where(m.Expense.status.in_(["approved", "paid"]), m.Expense.spent_on.between(first, last))
        .group_by(m.Expense.category).order_by(func.sum(m.Expense.amount).desc())
    )
    return {
        "headcount": headcount_on(end), "joined": len(joined), "left": len(left),
        "turnover": round(len(left) / average * 100, 1) if average else 0,
        "departments": headcount_by_department(db),
        "employment_types": [
            {"label": k, "value": v} for k, v in sorted(types.items(), key=lambda x: -x[1])
        ],
        "movement": [
            {
                "label": f"{date(year, n, 1):%b}",
                "joined": sum(p.hire_date.month == n for p in joined),
                "left": sum(p.termination_date.month == n for p in left),
            }
            for n in range(1, 13)
        ],
        "leave": [{"label": k, "value": v} for k, v in leave],
        "expenses": [{"label": k, "value": v} for k, v in expenses],
        "payroll": cost_by_month(db, year),
    }


@router.get("/reports/leave-balances")
def export_balances(user: AdminUser, db: DB, year: int = Query(ge=2000, le=2100)):
    people = db.scalars(select(m.Employee).where(employed_filter(db)).order_by(m.Employee.id)).all()
    return csv_response(
        f"leave-balances-{year}.csv",
        ["ID", "Employee", "Leave type", "Entitlement", "Adjustments", "Used", "Pending", "Remaining"],
        (
            [e.code, e.name, b["name"], b["entitlement"], b["adjustment"], b["used"], b["pending"], b["remaining"]]
            for e in people
            for b in leave_balances(db, e, year)
        ),
    )


@router.get("/reports/attendance-summary")
def export_attendance(user: AdminUser, db: DB, start: date, end: date):
    """Days and hours worked per employee, for a period."""
    expected = len(working_days(db, start, min(end, today(db)))) if end >= start else 0
    totals: dict[int, tuple[set, float]] = {}
    for a in db.scalars(select(m.Attendance).where(m.Attendance.date.between(start, end))):
        days, worked = totals.get(a.employee_id, (set(), 0.0))
        if a.clock_out:
            worked += (a.clock_out - a.clock_in).total_seconds() / 3600
        totals[a.employee_id] = (days | {a.date}, worked)
    people = db.scalars(select(m.Employee).where(m.Employee.id.in_(totals)).order_by(m.Employee.id)).all()
    return csv_response(
        f"attendance-summary-{start}-to-{end}.csv",
        ["ID", "Employee", "Working days in period", "Days attended", "Hours worked"],
        ([e.code, e.name, expected, len(totals[e.id][0]), round(totals[e.id][1], 2)] for e in people),
    )
