"""Home page data and HR reports."""
from collections import Counter
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from .. import models as m
from ..deps import DB, AdminUser, CurrentUser, is_admin, report_ids, scoped
from ..services import (
    company, csv_response, employed_filter, leave_balances, month_range, today, tz, working_days,
)
from .attendance import day_overview
from .employees import headcount_by_department
from .organization import announcement_dict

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


# ---------- Charts for everyone ----------
@router.get("/insights/me")
def my_insights(user: CurrentUser, db: DB):
    """Hours worked in each of the last eight weeks, including the current one."""
    now = today(db)
    monday = now - timedelta(now.weekday())
    weeks = [monday - timedelta(7 * n) for n in range(7, -1, -1)]
    hours = dict.fromkeys(weeks, 0.0)
    for a in db.scalars(
        select(m.Attendance).where(
            m.Attendance.employee_id == user.employee_id,
            m.Attendance.date >= weeks[0], m.Attendance.clock_out.is_not(None),
        )
    ):
        week = a.date - timedelta(a.date.weekday())
        if week in hours:
            hours[week] += (a.clock_out - a.clock_in).total_seconds() / 3600
    return {"hours": [{"date": w, "hours": round(h, 1)} for w, h in hours.items()]}


@router.get("/insights/team")
def team_insights(user: CurrentUser, db: DB):
    """Team attendance for the last ten finished working days."""
    now, c, zone = today(db), company(db), tz(db)
    span = working_days(db, now - timedelta(40), now - timedelta(1))[-10:]
    if not span:
        return {"attendance": []}
    people = db.scalars(
        scoped(db, user, select(m.Employee), m.Employee.id, "team").where(m.Employee.hire_date <= span[-1])
    ).all()
    first_in: dict[tuple[int, date], datetime] = {}
    for a in db.scalars(select(m.Attendance).where(m.Attendance.date.between(span[0], span[-1]))):
        key = (a.employee_id, a.date)
        first_in[key] = min(a.clock_in, first_in.get(key, a.clock_in))
    away = {
        (r.employee_id, d)
        for r in db.scalars(
            select(m.LeaveRequest).where(
                m.LeaveRequest.status == "approved",
                m.LeaveRequest.start_date <= span[-1], m.LeaveRequest.end_date >= span[0],
            )
        )
        for d in span if r.start_date <= d <= r.end_date
    }
    rows = []
    for d in span:
        limit = datetime.combine(d, c.work_start, zone) + timedelta(minutes=c.late_grace_minutes)
        row = {"date": d, "on_time": 0, "late": 0, "on_leave": 0, "not_in": 0}
        for p in people:
            if d < p.hire_date or (p.termination_date and d > p.termination_date):
                continue
            arrived, on_leave = first_in.get((p.id, d)), (p.id, d) in away
            if arrived:
                row["late" if arrived > limit and not on_leave else "on_time"] += 1
            else:
                row["on_leave" if on_leave else "not_in"] += 1
        rows.append(row)
    return {"attendance": rows}


# ---------- HR reports ----------
@router.get("/reports")
def reports(
    user: AdminUser, db: DB,
    year: int | None = Query(None, ge=2000, le=2100), department_id: int | None = None,
):
    """Company figures for a calendar year, or for the last 12 months when no year is given."""
    now = today(db)
    end_index = year * 12 + 11 if year else now.year * 12 + now.month - 1
    months = [divmod(n, 12) for n in range(end_index - 11, end_index + 1)]
    months = [(y, n + 1) for y, n in months]
    first, last = month_range(*months[0])[0], month_range(*months[-1])[1]

    query = select(m.Employee).options(selectinload(m.Employee.department))
    if department_id:
        query = query.where(m.Employee.department_id == department_id)
    people = db.scalars(query).all()

    def in_scope(q):
        return q.where(m.Employee.department_id == department_id) if department_id else q

    def headcount_on(day: date) -> int:
        return sum(
            p.hire_date <= day and (p.termination_date is None or p.termination_date >= day)
            for p in people
        )

    joined = [p for p in people if first <= p.hire_date <= min(last, now)]
    left = [p for p in people if p.termination_date and first <= p.termination_date <= min(last, now)]
    end = max(first, min(last, now))
    average = (headcount_on(first) + headcount_on(end)) / 2

    def tally(values) -> list[dict]:
        return [{"label": k, "value": v} for k, v in Counter(values).most_common()]

    current = [p for p in people if p.hire_date <= end and (not p.termination_date or p.termination_date >= end)]
    pay = {
        (y, n): (net, deductions)
        for y, n, net, deductions in db.execute(
            in_scope(
                select(m.PayrollRun.year, m.PayrollRun.month, func.sum(m.Payslip.net), func.sum(m.Payslip.deductions))
                .join(m.Payslip, m.Payslip.run_id == m.PayrollRun.id)
                .join(m.Employee, m.Payslip.employee_id == m.Employee.id)
                .where(m.PayrollRun.status != "draft")
            ).group_by(m.PayrollRun.year, m.PayrollRun.month)
        )
    }
    leave = db.execute(
        in_scope(
            select(m.LeaveType.name, func.sum(m.LeaveRequest.days))
            .join(m.LeaveRequest, m.LeaveRequest.leave_type_id == m.LeaveType.id)
            .join(m.Employee, m.LeaveRequest.employee_id == m.Employee.id)
            .where(m.LeaveRequest.status == "approved", m.LeaveRequest.start_date.between(first, last))
        ).group_by(m.LeaveType.name).order_by(func.sum(m.LeaveRequest.days).desc())
    )
    expenses = db.execute(
        in_scope(
            select(m.Expense.category, func.sum(m.Expense.amount))
            .join(m.Employee, m.Expense.employee_id == m.Employee.id)
            .where(m.Expense.status.in_(["approved", "paid"]), m.Expense.spent_on.between(first, last))
        ).group_by(m.Expense.category).order_by(func.sum(m.Expense.amount).desc())
    )
    trend = []
    for y, n in months:
        start, finish = month_range(y, n)
        net, deductions = pay.get((y, n), (0, 0))
        trend.append({
            "year": y, "month": n,
            # Empty for months that have not started
            "headcount": headcount_on(min(finish, now)) if start <= now else None,
            "joined": sum(start <= p.hire_date <= finish for p in joined),
            "left": sum(start <= p.termination_date <= finish for p in left),
            "net": net, "deductions": deductions,
        })
    return {
        "start": first, "end": last,
        "headcount": headcount_on(end), "joined": len(joined), "left": len(left),
        "turnover": round(len(left) / average * 100, 1) if average else 0,
        "months": trend,
        "departments": tally(p.department.name if p.department else "No department" for p in current),
        "employment_types": tally(p.employment_type for p in current),
        "leave": [{"label": k, "value": v} for k, v in leave],
        "expenses": [{"label": k, "value": v} for k, v in expenses],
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
