"""Business rules shared by several routers."""
import calendar
import csv
import io
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .database import utcnow

CENT = Decimal("0.01")
HALF = Decimal("0.5")


def money(value) -> Decimal:
    return Decimal(value).quantize(CENT, ROUND_HALF_UP)


# ---------- Company and calendar ----------
def company(db: Session) -> m.Company:
    row = db.scalar(select(m.Company))
    if row is None:
        raise HTTPException(409, "The company has not been set up yet")
    return row


def tz(db: Session) -> ZoneInfo:
    return ZoneInfo(company(db).timezone)


def today(db: Session) -> date:
    return datetime.now(tz(db)).date()


def working_days(db: Session, start: date, end: date) -> list[date]:
    """Dates from start to end that are neither days off nor public holidays."""
    weekdays = {int(d) for d in company(db).work_days.split(",") if d}
    holidays = set(db.scalars(select(m.Holiday.date).where(m.Holiday.date.between(start, end))))
    span = (start + timedelta(n) for n in range((end - start).days + 1))
    return [d for d in span if d.weekday() in weekdays and d not in holidays]


def month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


# ---------- Employment ----------
def is_employed(db: Session, e: m.Employee) -> bool:
    return e.termination_date is None or e.termination_date >= today(db)


def employed_filter(db: Session):
    return or_(m.Employee.termination_date.is_(None), m.Employee.termination_date >= today(db))


def person(e: m.Employee | None) -> dict | None:
    return {"id": e.id, "name": e.name, "job_title": e.job_title} if e else None


def salary_on(e: m.Employee, day: date) -> Decimal | None:
    current = None
    for s in e.salaries:  # ordered by effective_date
        if s.effective_date <= day:
            current = s.amount
    return current


# ---------- Notifications and audit ----------
def notify(db: Session, employee_id: int, message: str, link: str | None = None) -> None:
    db.add(m.Notification(employee_id=employee_id, message=message[:300], link=link))


def notify_approvers(db: Session, e: m.Employee, message: str, link: str) -> None:
    """Tell the manager, or HR when there is no manager who can act."""
    from .deps import active_admin_ids

    if e.manager and is_employed(db, e.manager):
        targets = [e.manager_id]
    else:
        targets = active_admin_ids(db)
    for t in targets:
        notify(db, t, message, link)


def audit(db: Session, user: m.User | None, action: str, detail: str) -> None:
    db.add(
        m.AuditLog(actor_id=user.employee_id if user else None, action=action, detail=detail[:500])
    )


# ---------- Leave ----------
def entitlement(e: m.Employee, lt: m.LeaveType, year: int) -> Decimal | None:
    """Yearly allowance; people who join mid-year get a share, rounded to half days."""
    if lt.days_per_year is None:
        return None
    if e.hire_date.year > year:
        return Decimal(0)
    if e.hire_date.year < year:
        return lt.days_per_year
    share = lt.days_per_year * (13 - e.hire_date.month) / 12
    return (share / HALF).quantize(Decimal(1), ROUND_HALF_UP) * HALF


def leave_balances(db: Session, e: m.Employee, year: int) -> list[dict]:
    first, last = date(year, 1, 1), date(year, 12, 31)
    used = {
        (type_id, status): days
        for type_id, status, days in db.execute(
            select(m.LeaveRequest.leave_type_id, m.LeaveRequest.status, func.sum(m.LeaveRequest.days))
            .where(
                m.LeaveRequest.employee_id == e.id,
                m.LeaveRequest.start_date.between(first, last),
                m.LeaveRequest.status.in_(["approved", "pending"]),
            )
            .group_by(m.LeaveRequest.leave_type_id, m.LeaveRequest.status)
        )
    }
    adjusted = dict(
        db.execute(
            select(m.LeaveAdjustment.leave_type_id, func.sum(m.LeaveAdjustment.days))
            .where(m.LeaveAdjustment.employee_id == e.id, m.LeaveAdjustment.year == year)
            .group_by(m.LeaveAdjustment.leave_type_id)
        ).all()
    )
    result = []
    for lt in db.scalars(select(m.LeaveType).where(m.LeaveType.active).order_by(m.LeaveType.id)):
        allowance = entitlement(e, lt, year)
        taken = used.get((lt.id, "approved"), Decimal(0))
        pending = used.get((lt.id, "pending"), Decimal(0))
        extra = adjusted.get(lt.id, Decimal(0))
        result.append(
            {
                "leave_type_id": lt.id,
                "name": lt.name,
                "paid": lt.paid,
                "entitlement": allowance,
                "adjustment": extra,
                "used": taken,
                "pending": pending,
                "remaining": None if allowance is None else allowance + extra - taken - pending,
            }
        )
    return result


# ---------- Checklists ----------
def create_tasks(db: Session, e: m.Employee, kind: str, anchor: date) -> None:
    for t in db.scalars(select(m.TaskTemplate).where(m.TaskTemplate.kind == kind)):
        assignee = {"employee": e.id, "manager": e.manager_id, "hr": None}[t.assignee]
        db.add(
            m.Task(
                employee_id=e.id,
                assignee_id=assignee,
                kind=kind,
                title=t.title,
                due_date=anchor + timedelta(t.offset_days),
            )
        )


# ---------- Payroll ----------
def calculate_payslip(db: Session, slip: m.Payslip) -> None:
    """Recalculate a draft payslip. Manual lines are kept, automatic ones rebuilt.

    Base pay is the monthly salary spread over the month's working days, so joining,
    leaving, a mid-month raise and unpaid leave are all prorated the same way.
    Percentage earnings apply to base pay; percentage deductions apply to gross pay.
    """
    e = slip.employee
    first, last = month_range(slip.run.year, slip.run.month)
    month_days = working_days(db, first, last)
    total = len(month_days)

    unpaid: dict[date, Decimal] = {}
    requests = db.scalars(
        select(m.LeaveRequest)
        .join(m.LeaveType)
        .where(
            m.LeaveRequest.employee_id == e.id,
            m.LeaveRequest.status == "approved",
            m.LeaveType.paid.is_(False),
            m.LeaveRequest.start_date <= last,
            m.LeaveRequest.end_date >= first,
        )
    )
    for r in requests:
        for d in month_days:
            if r.start_date <= d <= r.end_date:
                unpaid[d] = HALF if r.half_day else Decimal(1)

    base = unpaid_amount = paid_days = Decimal(0)
    for d in month_days:
        if d < e.hire_date or (e.termination_date and d > e.termination_date):
            continue
        rate = Decimal(salary_on(e, d) or 0) / total
        base += rate
        unpaid_amount += rate * unpaid.get(d, Decimal(0))
        paid_days += 1 - unpaid.get(d, Decimal(0))

    base, unpaid_amount = money(base), money(unpaid_amount)
    earned = base - unpaid_amount
    manual = [line for line in slip.lines if line.manual]
    auto = [m.PayslipLine(label="Base pay", kind="earning", amount=base)]
    if unpaid_amount:
        auto.append(m.PayslipLine(label="Unpaid leave", kind="earning", amount=-unpaid_amount))

    components = db.scalars(
        select(m.PayComponent).where(m.PayComponent.active).order_by(m.PayComponent.id)
    ).all()

    def amount_of(c: m.PayComponent, basis: Decimal) -> Decimal:
        return money(basis * c.value / 100) if c.calc == "percent" else money(c.value)

    for c in components:
        if c.kind == "earning":
            auto.append(m.PayslipLine(label=c.name, kind="earning", amount=amount_of(c, earned)))
    gross = sum((x.amount for x in auto + manual if x.kind == "earning"), Decimal(0))
    for c in components:
        if c.kind == "deduction":
            auto.append(m.PayslipLine(label=c.name, kind="deduction", amount=amount_of(c, gross)))
    deductions = sum((x.amount for x in auto + manual if x.kind == "deduction"), Decimal(0))

    for line in auto:
        line.manual = False
    slip.lines = auto + manual
    slip.base_salary = salary_on(e, min(last, e.termination_date or last)) or Decimal(0)
    slip.working_days, slip.paid_days = Decimal(total), paid_days
    slip.gross, slip.deductions, slip.net = gross, deductions, gross - deductions


# ---------- CSV ----------
def csv_response(filename: str, header: list[str], rows) -> Response:
    def safe(value):
        # Stop spreadsheet apps from running user-entered text as a formula
        if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
            return "'" + value
        return "" if value is None else value

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([safe(v) for v in row] for row in rows)
    return Response(
        "\ufeff" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def local_time(db: Session, value: datetime | None) -> str | None:
    return value.astimezone(tz(db)).strftime("%H:%M") if value else None
