import secrets
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field
from sqlalchemy import func, or_, select

from .. import models as m
from ..deps import (
    DB, AdminUser, CurrentUser, Email, Input, Name, Short, Text,
    active_admin_ids, check_exists, get_or_404, hash_password, is_admin, manages, paginate,
    report_ids, scoped,
)
from ..services import (
    audit, create_tasks, csv_response, employed_filter, is_employed, notify, person, salary_on, today,
)

router = APIRouter(prefix="/employees", tags=["Employees"])

EmploymentType = Literal["full_time", "part_time", "contract", "intern"]
Amount = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]

JOB_FIELDS = ["employment_type", "hire_date", "probation_end", "termination_date", "termination_reason"]
PRIVATE_FIELDS = [
    "personal_email", "date_of_birth", "gender", "address",
    "emergency_name", "emergency_relationship", "emergency_phone",
]
PAY_FIELDS = ["bank_name", "bank_account", "tax_id"]
SELF_EDITABLE = {
    "phone", "personal_email", "date_of_birth", "gender", "address", "emergency_name",
    "emergency_relationship", "emergency_phone", "bank_name", "bank_account", "tax_id",
}
REQUIRED = {"first_name", "last_name", "work_email", "job_title", "employment_type", "hire_date"}


def summary(db, e: m.Employee) -> dict:
    """Directory information, visible to every colleague."""
    return {
        "id": e.id, "code": e.code, "name": e.name,
        "first_name": e.first_name, "last_name": e.last_name,
        "work_email": e.work_email, "phone": e.phone, "job_title": e.job_title,
        "department_id": e.department_id,
        "department": e.department.name if e.department else None,
        "manager_id": e.manager_id, "manager": person(e.manager),
        "location": e.location,
        "status": "active" if is_employed(db, e) else "left",
    }


def detail(db, user: m.User, e: m.Employee) -> dict:
    """Full profile, limited to what the viewer may see."""
    own, admin = e.id == user.employee_id, is_admin(user)
    team = manages(db, user, e.id)
    data = summary(db, e) | {
        "access": {"personal": own or admin, "pay": own or admin, "job": own or team, "admin": admin}
    }
    fields = []
    if own or team:
        fields += JOB_FIELDS
    if own or admin:
        fields += PRIVATE_FIELDS + PAY_FIELDS
        data["salary"] = salary_on(e, today(db))
        data["salary_history"] = [
            {"id": s.id, "effective_date": s.effective_date, "amount": s.amount, "reason": s.reason}
            for s in reversed(e.salaries)
        ]
    if admin:
        u = e.user
        data["account"] = u and {"role": u.role, "is_active": u.is_active, "last_login": u.last_login}
    data |= {f: getattr(e, f) for f in fields}
    data["reports"] = [
        person(r)
        for r in db.scalars(
            select(m.Employee)
            .where(m.Employee.manager_id == e.id, employed_filter(db))
            .order_by(m.Employee.first_name)
        )
    ]
    return data


@router.get("")
def list_employees(
    user: CurrentUser, db: DB,
    q: str = "", department_id: int | None = None, employment_type: EmploymentType | None = None,
    status: Literal["active", "left"] = "active",
    page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
):
    query = select(m.Employee).order_by(m.Employee.first_name, m.Employee.last_name, m.Employee.id)
    if status == "left":
        if not is_admin(user):
            raise HTTPException(403, "Only HR admins can see former employees")
        query = query.where(m.Employee.termination_date < today(db))
    else:
        query = query.where(employed_filter(db))
    for word in q.split():
        query = query.where(
            or_(
                *(
                    col.icontains(word, autoescape=True)
                    for col in (
                        m.Employee.first_name, m.Employee.last_name,
                        m.Employee.work_email, m.Employee.job_title,
                    )
                )
            )
        )
    if department_id:
        query = query.where(m.Employee.department_id == department_id)
    if employment_type:
        query = query.where(m.Employee.employment_type == employment_type)
    return paginate(db, query, page, size, lambda e: summary(db, e))


@router.get("/options")
def options(user: CurrentUser, db: DB, scope: Literal["all", "team"] = "all"):
    """Names for select inputs."""
    query = select(m.Employee).where(employed_filter(db)).order_by(m.Employee.first_name)
    if scope == "team":
        query = scoped(db, user, query, m.Employee.id, "team")
    return [person(e) for e in db.scalars(query)]


@router.get("/org-chart")
def org_chart(user: CurrentUser, db: DB):
    people = db.scalars(
        select(m.Employee).where(employed_filter(db)).order_by(m.Employee.first_name)
    ).all()
    return [
        person(e) | {"manager_id": e.manager_id, "department": e.department.name if e.department else None}
        for e in people
    ]


@router.get("/export")
def export(user: AdminUser, db: DB):
    people = db.scalars(select(m.Employee).order_by(m.Employee.id)).all()
    audit(db, user, "employee.export", f"Exported {len(people)} employee records")
    db.commit()
    return csv_response(
        "employees.csv",
        ["ID", "First name", "Last name", "Work email", "Phone", "Job title", "Department", "Manager",
         "Employment type", "Location", "Hire date", "Last day", "Monthly salary"],
        (
            [e.code, e.first_name, e.last_name, e.work_email, e.phone, e.job_title,
             e.department.name if e.department else None, e.manager.name if e.manager else None,
             e.employment_type, e.location, e.hire_date, e.termination_date, salary_on(e, today(db))]
            for e in people
        ),
    )


# ---------- Create ----------
class EmployeeIn(Input):
    first_name: Name
    last_name: Name
    work_email: Email
    job_title: Short = Field(min_length=1)
    department_id: int | None = None
    manager_id: int | None = None
    employment_type: EmploymentType = "full_time"
    location: Short | None = None
    hire_date: date
    probation_end: date | None = None
    monthly_salary: Amount | None = None


def check_email_free(db, email: str, own_id: int | None = None) -> None:
    other = db.scalar(select(m.Employee).where(m.Employee.work_email == email))
    if other and other.id != own_id:
        raise HTTPException(409, "Another employee already uses this work email")


def create_employee(db, user: m.User, data: EmployeeIn, **extra) -> tuple[m.Employee, str]:
    """Add an employee with a login, starting salary and onboarding tasks."""
    check_email_free(db, data.work_email)
    check_exists(db, m.Department, data.department_id, "Department")
    check_exists(db, m.Employee, data.manager_id, "Manager")
    e = m.Employee(**data.model_dump(exclude={"monthly_salary"}), **extra)
    password = secrets.token_urlsafe(9)
    e.user = m.User(password_hash=hash_password(password))
    if data.monthly_salary is not None:
        e.salaries = [
            m.Salary(effective_date=data.hire_date, amount=data.monthly_salary, reason="Starting salary")
        ]
    db.add(e)
    db.flush()
    create_tasks(db, e, "onboarding", data.hire_date)
    notify(db, e.id, f"Welcome, {e.first_name}. Your onboarding tasks are ready", "/tasks")
    if e.manager_id:
        notify(db, e.manager_id, f"{e.name} joins your team on {e.hire_date:%d %b %Y}", f"/people/{e.id}")
    audit(db, user, "employee.create", f"Added {e.name} ({e.code})")
    return e, password


@router.post("", status_code=201)
def create(data: EmployeeIn, user: AdminUser, db: DB):
    e, password = create_employee(db, user, data)
    db.commit()
    return {"id": e.id, "name": e.name, "work_email": e.work_email, "temporary_password": password}


# ---------- Read and update ----------
@router.get("/{id}")
def get(id: int, user: CurrentUser, db: DB):
    e = get_or_404(db, m.Employee, id)
    if not is_employed(db, e) and not is_admin(user):
        raise HTTPException(404, "Employee not found")
    return detail(db, user, e)


class EmployeePatch(Input):
    first_name: Name | None = None
    last_name: Name | None = None
    work_email: Email | None = None
    job_title: Short | None = Field(None, min_length=1)
    department_id: int | None = None
    manager_id: int | None = None
    employment_type: EmploymentType | None = None
    location: Short | None = None
    hire_date: date | None = None
    probation_end: date | None = None
    phone: Annotated[str, Field(max_length=40)] | None = None
    personal_email: Email | None = None
    date_of_birth: date | None = None
    gender: Annotated[str, Field(max_length=30)] | None = None
    address: Text | None = None
    emergency_name: Short | None = None
    emergency_relationship: Annotated[str, Field(max_length=60)] | None = None
    emergency_phone: Annotated[str, Field(max_length=40)] | None = None
    bank_name: Short | None = None
    bank_account: Annotated[str, Field(max_length=60)] | None = None
    tax_id: Annotated[str, Field(max_length=60)] | None = None


@router.patch("/{id}")
def update(id: int, data: EmployeePatch, user: CurrentUser, db: DB):
    e = get_or_404(db, m.Employee, id)
    values = data.model_dump(exclude_unset=True)
    if not is_admin(user):
        if id != user.employee_id:
            raise HTTPException(403, "You can only edit your own details")
        if set(values) - SELF_EDITABLE:
            raise HTTPException(403, "Ask HR to change job details")
    for field in REQUIRED & set(values):
        if values[field] is None:
            raise HTTPException(422, f"{field.replace('_', ' ').capitalize()} is required")
    if "work_email" in values:
        check_email_free(db, values["work_email"], id)
    check_exists(db, m.Department, values.get("department_id"), "Department")
    manager_id = values.get("manager_id")
    check_exists(db, m.Employee, manager_id, "Manager")
    if manager_id and (manager_id == id or manager_id in report_ids(db, id)):
        raise HTTPException(422, "An employee cannot report to themselves or to someone in their own team")
    changed = [k for k, v in values.items() if getattr(e, k) != v]
    for k in changed:
        setattr(e, k, values[k])
    if changed:
        names = ", ".join(c.replace("_", " ") for c in changed)
        audit(db, user, "employee.update", f"Updated {e.name}: {names}")
    db.commit()
    return detail(db, user, e)


class SalaryIn(Input):
    amount: Amount
    effective_date: date
    reason: Text | None = None


@router.post("/{id}/salary", status_code=201)
def set_salary(id: int, data: SalaryIn, user: AdminUser, db: DB):
    e = get_or_404(db, m.Employee, id)
    if data.effective_date < e.hire_date:
        raise HTTPException(422, "Effective date cannot be before the hire date")
    if any(s.effective_date == data.effective_date for s in e.salaries):
        raise HTTPException(409, "A salary change already exists for this date. Remove it first")
    db.add(m.Salary(employee_id=id, **data.model_dump()))
    audit(db, user, "salary.change", f"Set salary for {e.name} from {data.effective_date}")
    db.commit()
    db.refresh(e)
    return detail(db, user, e)


@router.delete("/{id}/salary/{salary_id}")
def delete_salary(id: int, salary_id: int, user: AdminUser, db: DB):
    s = get_or_404(db, m.Salary, salary_id)
    if s.employee_id != id:
        raise HTTPException(404, "Salary not found")
    e = s.employee
    db.delete(s)
    audit(db, user, "salary.delete", f"Removed the {s.effective_date} salary entry for {e.name}")
    db.commit()
    db.refresh(e)
    return detail(db, user, e)


# ---------- Leaving ----------
class TerminateIn(Input):
    last_day: date
    reason: Text | None = None
    new_manager_id: int | None = None


@router.post("/{id}/terminate")
def terminate(id: int, data: TerminateIn, user: AdminUser, db: DB):
    e = get_or_404(db, m.Employee, id)
    if e.termination_date:
        raise HTTPException(409, "This employee already has a last day")
    if data.last_day < e.hire_date:
        raise HTTPException(422, "Last day cannot be before the hire date")
    if active_admin_ids(db) == [id]:
        raise HTTPException(409, "This is the only HR admin. Make someone else an admin first")
    check_exists(db, m.Employee, data.new_manager_id, "Manager")
    new_manager = data.new_manager_id or e.manager_id
    if new_manager and (new_manager == id or new_manager in report_ids(db, id) and
                        db.get(m.Employee, new_manager).manager_id != id):
        raise HTTPException(422, "Choose a direct report or someone outside this team as the new manager")
    for r in db.scalars(select(m.Employee).where(m.Employee.manager_id == id)).all():
        r.manager_id = e.manager_id if r.id == new_manager else new_manager
    e.termination_date, e.termination_reason = data.last_day, data.reason
    for r in db.scalars(
        select(m.LeaveRequest).where(
            m.LeaveRequest.employee_id == id,
            m.LeaveRequest.start_date > data.last_day,
            m.LeaveRequest.status.in_(["pending", "approved"]),
        )
    ):
        r.status, r.decision_note = "cancelled", "Cancelled because the employee is leaving"
    create_tasks(db, e, "offboarding", data.last_day)
    audit(db, user, "employee.terminate", f"Set last day of {e.name} to {data.last_day}")
    db.commit()
    return detail(db, user, e)


@router.post("/{id}/reinstate")
def reinstate(id: int, user: AdminUser, db: DB):
    e = get_or_404(db, m.Employee, id)
    if not e.termination_date:
        raise HTTPException(409, "This employee is not leaving")
    e.termination_date = e.termination_reason = None
    for t in db.scalars(
        select(m.Task).where(m.Task.employee_id == id, m.Task.kind == "offboarding", m.Task.done_at.is_(None))
    ).all():
        db.delete(t)
    audit(db, user, "employee.reinstate", f"Reinstated {e.name}")
    db.commit()
    return detail(db, user, e)


# ---------- Account ----------
class AccountIn(Input):
    role: Literal["admin", "employee"]
    is_active: bool


@router.put("/{id}/account")
def update_account(id: int, data: AccountIn, user: AdminUser, db: DB):
    e = get_or_404(db, m.Employee, id)
    if (data.role != "admin" or not data.is_active) and active_admin_ids(db) == [id]:
        raise HTTPException(409, "At least one active HR admin is required")
    if e.user is None:
        raise HTTPException(409, "Create a login for this employee first")
    e.user.role, e.user.is_active = data.role, data.is_active
    state = "enabled" if data.is_active else "disabled"
    audit(db, user, "account.update", f"Set {e.name} to {data.role}, login {state}")
    db.commit()
    return detail(db, user, e)


@router.post("/{id}/reset-password")
def reset_password(id: int, user: AdminUser, db: DB):
    """Issue a temporary password, creating the login if it does not exist."""
    e = get_or_404(db, m.Employee, id)
    if id == user.employee_id:
        raise HTTPException(409, "Use Change password for your own account")
    password = secrets.token_urlsafe(9)
    if e.user is None:
        e.user = m.User(password_hash="")
        db.flush()
    u = e.user
    u.password_hash = hash_password(password)
    u.must_change_password, u.failed_logins, u.locked_until = True, 0, None
    u.token_version += 1
    audit(db, user, "account.reset_password", f"Reset the password of {e.name}")
    db.commit()
    return {"name": e.name, "work_email": e.work_email, "temporary_password": password}


def headcount_by_department(db) -> list[dict]:
    rows = db.execute(
        select(m.Department.name, func.count(m.Employee.id))
        .select_from(m.Employee)
        .outerjoin(m.Department)
        .where(employed_filter(db))
        .group_by(m.Department.name)
        .order_by(func.count(m.Employee.id).desc())
    )
    return [{"label": name or "No department", "value": count} for name, count in rows]
