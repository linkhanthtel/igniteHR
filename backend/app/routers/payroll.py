from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from .. import models as m
from ..database import utcnow
from ..deps import DB, AdminUser, CurrentUser, Input, Short, get_or_404, is_admin
from ..services import (
    audit, calculate_payslip, company, csv_response, month_range, notify, person, today,
)

router = APIRouter(prefix="/payroll", tags=["Payroll"])


# ---------- Recurring components ----------
class ComponentIn(Input):
    name: Short = Field(min_length=1, max_length=80)
    kind: Literal["earning", "deduction"]
    calc: Literal["percent", "fixed"]
    value: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
    active: bool = True


def _check_component(db, data: ComponentIn, own_id=None):
    if data.calc == "percent" and data.value > 100:
        raise HTTPException(422, "A percentage cannot be more than 100")
    other = db.scalar(select(m.PayComponent).where(m.PayComponent.name == data.name))
    if other and other.id != own_id:
        raise HTTPException(409, "A pay component with this name already exists")


@router.get("/components")
def components(user: AdminUser, db: DB):
    return [
        {"id": c.id, "name": c.name, "kind": c.kind, "calc": c.calc, "value": c.value, "active": c.active}
        for c in db.scalars(select(m.PayComponent).order_by(m.PayComponent.id))
    ]


@router.post("/components", status_code=201)
def add_component(data: ComponentIn, user: AdminUser, db: DB):
    _check_component(db, data)
    c = m.PayComponent(**data.model_dump())
    db.add(c)
    audit(db, user, "pay_component.create", f"Added {c.kind} {c.name}")
    db.commit()
    return {"id": c.id}


@router.put("/components/{id}")
def edit_component(id: int, data: ComponentIn, user: AdminUser, db: DB):
    c = get_or_404(db, m.PayComponent, id)
    _check_component(db, data, id)
    for k, v in data.model_dump().items():
        setattr(c, k, v)
    audit(db, user, "pay_component.update", f"Updated {c.kind} {c.name}")
    db.commit()
    return {"id": id}


@router.delete("/components/{id}", status_code=204)
def delete_component(id: int, user: AdminUser, db: DB):
    c = get_or_404(db, m.PayComponent, id)
    db.delete(c)
    audit(db, user, "pay_component.delete", f"Deleted {c.kind} {c.name}")
    db.commit()


# ---------- Runs ----------
def run_dict(run: m.PayrollRun) -> dict:
    slips = run.payslips
    return {
        "id": run.id, "year": run.year, "month": run.month, "status": run.status,
        "employees": len(slips),
        "gross": sum((s.gross for s in slips), Decimal(0)),
        "deductions": sum((s.deductions for s in slips), Decimal(0)),
        "net": sum((s.net for s in slips), Decimal(0)),
        "finalized_at": run.finalized_at, "paid_at": run.paid_at,
    }


def slip_dict(s: m.Payslip) -> dict:
    return {
        "id": s.id, "run_id": s.run_id, "employee": person(s.employee), "code": s.employee.code,
        "year": s.run.year, "month": s.run.month, "status": s.run.status,
        "base_salary": s.base_salary, "working_days": s.working_days, "paid_days": s.paid_days,
        "gross": s.gross, "deductions": s.deductions, "net": s.net,
    }


def eligible(db, run: m.PayrollRun) -> list[m.Employee]:
    first, last = month_range(run.year, run.month)
    return list(
        db.scalars(
            select(m.Employee)
            .where(
                m.Employee.hire_date <= last,
                or_(m.Employee.termination_date.is_(None), m.Employee.termination_date >= first),
            )
            .options(selectinload(m.Employee.salaries))
            .order_by(m.Employee.first_name)
        )
    )


def has_salary(e: m.Employee, last: date) -> bool:
    return any(s.effective_date <= last for s in e.salaries)


def recalculate(db, run: m.PayrollRun) -> None:
    _, last = month_range(run.year, run.month)
    people = {e.id: e for e in eligible(db, run) if has_salary(e, last)}
    for slip in list(run.payslips):
        if slip.employee_id not in people:
            run.payslips.remove(slip)
    existing = {s.employee_id for s in run.payslips}
    for id_, e in people.items():
        if id_ not in existing:
            run.payslips.append(m.Payslip(employee=e))
    for slip in run.payslips:
        calculate_payslip(db, slip)


def draft(run: m.PayrollRun) -> None:
    if run.status != "draft":
        raise HTTPException(409, "This payroll is finalized. Reopen it to make changes")


class RunIn(Input):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)


@router.get("/runs")
def runs(user: AdminUser, db: DB):
    rows = db.scalars(
        select(m.PayrollRun).options(selectinload(m.PayrollRun.payslips))
        .order_by(m.PayrollRun.year.desc(), m.PayrollRun.month.desc())
    )
    return [run_dict(r) for r in rows]


@router.post("/runs", status_code=201)
def create_run(data: RunIn, user: AdminUser, db: DB):
    if db.scalar(select(m.PayrollRun).filter_by(year=data.year, month=data.month)):
        raise HTTPException(409, "Payroll for this month already exists")
    if month_range(data.year, data.month)[0] > today(db):
        raise HTTPException(422, "Payroll cannot be run for a future month")
    run = m.PayrollRun(**data.model_dump(), status="draft")
    db.add(run)
    db.flush()
    recalculate(db, run)
    audit(db, user, "payroll.create", f"Created payroll for {run.month}/{run.year}")
    db.commit()
    return run_dict(run)


@router.get("/runs/{id}")
def get_run(id: int, user: AdminUser, db: DB):
    run = get_or_404(db, m.PayrollRun, id)
    _, last = month_range(run.year, run.month)
    return run_dict(run) | {
        "payslips": [slip_dict(s) for s in sorted(run.payslips, key=lambda s: s.employee.name)],
        "missing_salary": [person(e) for e in eligible(db, run) if not has_salary(e, last)],
    }


@router.post("/runs/{id}/recalculate")
def recalculate_run(id: int, user: AdminUser, db: DB):
    run = get_or_404(db, m.PayrollRun, id)
    draft(run)
    recalculate(db, run)
    db.commit()
    return run_dict(run)


@router.post("/runs/{id}/finalize")
def finalize(id: int, user: AdminUser, db: DB):
    run = get_or_404(db, m.PayrollRun, id)
    draft(run)
    recalculate(db, run)
    if not run.payslips:
        raise HTTPException(409, "There are no payslips to finalize")
    negative = [s.employee.name for s in run.payslips if s.net < 0]
    if negative:
        raise HTTPException(409, f"Net pay is below zero for {', '.join(negative)}")
    run.status, run.finalized_at = "finalized", utcnow()
    for s in run.payslips:
        notify(db, s.employee_id, f"Your payslip for {date(run.year, run.month, 1):%B %Y} is ready", f"/payslips/{s.id}")
    audit(db, user, "payroll.finalize", f"Finalized payroll for {run.month}/{run.year}")
    db.commit()
    return run_dict(run)


@router.post("/runs/{id}/reopen")
def reopen(id: int, user: AdminUser, db: DB):
    run = get_or_404(db, m.PayrollRun, id)
    if run.status != "finalized":
        raise HTTPException(409, "Only finalized payroll that has not been paid can be reopened")
    run.status, run.finalized_at = "draft", None
    audit(db, user, "payroll.reopen", f"Reopened payroll for {run.month}/{run.year}")
    db.commit()
    return run_dict(run)


@router.post("/runs/{id}/paid")
def mark_paid(id: int, user: AdminUser, db: DB):
    run = get_or_404(db, m.PayrollRun, id)
    if run.status != "finalized":
        raise HTTPException(409, "Finalize this payroll before marking it as paid")
    run.status, run.paid_at = "paid", utcnow()
    audit(db, user, "payroll.paid", f"Marked payroll for {run.month}/{run.year} as paid")
    db.commit()
    return run_dict(run)


@router.delete("/runs/{id}", status_code=204)
def delete_run(id: int, user: AdminUser, db: DB):
    run = get_or_404(db, m.PayrollRun, id)
    draft(run)
    db.delete(run)
    audit(db, user, "payroll.delete", f"Deleted draft payroll for {run.month}/{run.year}")
    db.commit()


@router.get("/runs/{id}/export")
def export(id: int, user: AdminUser, db: DB):
    """Payment file for the bank or the accountant."""
    run = get_or_404(db, m.PayrollRun, id)
    audit(db, user, "payroll.export", f"Exported payroll for {run.month}/{run.year}")
    db.commit()
    return csv_response(
        f"payroll-{run.year}-{run.month:02d}.csv",
        ["ID", "Employee", "Bank", "Account", "Tax ID", "Gross", "Deductions", "Net"],
        (
            [s.employee.code, s.employee.name, s.employee.bank_name, s.employee.bank_account,
             s.employee.tax_id, s.gross, s.deductions, s.net]
            for s in sorted(run.payslips, key=lambda s: s.employee.name)
        ),
    )


# ---------- Payslips ----------
@router.get("/payslips")
def my_payslips(user: CurrentUser, db: DB):
    rows = db.scalars(
        select(m.Payslip).join(m.PayrollRun)
        .where(m.Payslip.employee_id == user.employee_id, m.PayrollRun.status != "draft")
        .order_by(m.PayrollRun.year.desc(), m.PayrollRun.month.desc())
    )
    return [slip_dict(s) for s in rows]


@router.get("/payslips/{id}")
def payslip(id: int, user: CurrentUser, db: DB):
    s = db.get(m.Payslip, id)
    own = s is not None and s.employee_id == user.employee_id and s.run.status != "draft"
    if s is None or not (own or is_admin(user)):
        raise HTTPException(404, "Payslip not found")
    e = s.employee
    return slip_dict(s) | {
        "company": company(db).name, "department": e.department.name if e.department else None,
        "bank_name": e.bank_name,
        "bank_account": f"ending {e.bank_account[-4:]}" if e.bank_account else None,
        "lines": [
            {"id": x.id, "label": x.label, "kind": x.kind, "amount": x.amount, "manual": x.manual}
            for x in s.lines
        ],
    }


class LineIn(Input):
    label: Short = Field(min_length=1)
    kind: Literal["earning", "deduction"]
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


@router.post("/payslips/{id}/lines", status_code=201)
def add_line(id: int, data: LineIn, user: AdminUser, db: DB):
    s = get_or_404(db, m.Payslip, id)
    draft(s.run)
    s.lines.append(m.PayslipLine(**data.model_dump(), manual=True))
    calculate_payslip(db, s)
    audit(db, user, "payslip.line", f"Added {data.kind} {data.label} ({data.amount}) for {s.employee.name}")
    db.commit()
    return slip_dict(s)


@router.delete("/payslips/{id}/lines/{line_id}")
def delete_line(id: int, line_id: int, user: AdminUser, db: DB):
    s = get_or_404(db, m.Payslip, id)
    draft(s.run)
    line = next((x for x in s.lines if x.id == line_id and x.manual), None)
    if line is None:
        raise HTTPException(404, "Line not found")
    s.lines.remove(line)
    calculate_payslip(db, s)
    audit(db, user, "payslip.line", f"Removed {line.label} for {s.employee.name}")
    db.commit()
    return slip_dict(s)


def cost_by_month(db, year: int) -> list[dict]:
    rows = dict(
        db.execute(
            select(m.PayrollRun.month, func.sum(m.Payslip.gross)).join(m.Payslip)
            .where(m.PayrollRun.year == year, m.PayrollRun.status != "draft")
            .group_by(m.PayrollRun.month)
        ).all()
    )
    return [{"label": f"{date(year, n, 1):%b}", "value": rows.get(n, 0)} for n in range(1, 13)]
