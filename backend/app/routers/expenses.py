from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field
from sqlalchemy import select

from .. import models as m
from ..database import utcnow
from ..deps import (
    DB, AdminUser, CurrentUser, Input, Text, can_decide, get_or_404, is_admin, paginate,
    require_decide, scoped,
)
from ..services import audit, company, notify, notify_approvers, person, today
from .files import file_dict, own_upload

router = APIRouter(prefix="/expenses", tags=["Expenses"])


class ExpenseIn(Input):
    category: Literal["travel", "meals", "accommodation", "equipment", "training", "other"]
    description: Text = Field(min_length=1)
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    spent_on: date
    receipt_id: int | None = None


def to_dict(db, user, x: m.Expense) -> dict:
    return {
        "id": x.id, "employee": person(x.employee), "category": x.category,
        "description": x.description, "amount": x.amount, "spent_on": x.spent_on,
        "receipt": file_dict(x.receipt), "status": x.status,
        "decided_by": person(x.decided_by), "decision_note": x.decision_note,
        "created_at": x.created_at, "paid_at": x.paid_at,
        "can_decide": x.status == "pending" and can_decide(db, user, x.employee_id),
        "can_pay": x.status == "approved" and is_admin(user),
        "can_delete": x.status == "pending" and x.employee_id == user.employee_id,
    }


@router.get("")
def list_expenses(
    user: CurrentUser, db: DB, scope: Literal["mine", "team"] = "mine",
    status: Literal["pending", "approved", "rejected", "paid"] | None = None,
    page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
):
    query = scoped(db, user, select(m.Expense), m.Expense.employee_id, scope)
    if status:
        query = query.where(m.Expense.status == status)
    return paginate(
        db, query.order_by(m.Expense.spent_on.desc(), m.Expense.id.desc()), page, size,
        lambda x: to_dict(db, user, x),
    )


@router.post("", status_code=201)
def submit(data: ExpenseIn, user: CurrentUser, db: DB):
    if data.spent_on > today(db):
        raise HTTPException(422, "The expense date cannot be in the future")
    own_upload(db, user, data.receipt_id)
    x = m.Expense(**data.model_dump(), employee_id=user.employee_id, status="pending")
    db.add(x)
    e = user.employee
    notify_approvers(db, e, f"{e.name} claimed {data.amount:,.2f} {company(db).currency} for {data.category}", "/expenses?tab=team")
    db.commit()
    return to_dict(db, user, x)


class DecisionIn(Input):
    decision: Literal["approved", "rejected"]
    note: Text | None = None


@router.post("/{id}/decision")
def decide(id: int, data: DecisionIn, user: CurrentUser, db: DB):
    x = get_or_404(db, m.Expense, id)
    require_decide(db, user, x.employee_id)
    if x.status != "pending":
        raise HTTPException(409, f"This claim is already {x.status}")
    x.status, x.decision_note, x.decided_by_id = data.decision, data.note, user.employee_id
    notify(db, x.employee_id, f"Your expense claim '{x.description[:80]}' was {data.decision}", "/expenses")
    audit(db, user, f"expense.{data.decision}", f"{x.employee.name}: {x.amount} for {x.description}")
    db.commit()
    db.refresh(x)
    return to_dict(db, user, x)


@router.post("/{id}/paid")
def mark_paid(id: int, user: AdminUser, db: DB):
    x = get_or_404(db, m.Expense, id)
    if x.status != "approved":
        raise HTTPException(409, "Only approved claims can be marked as paid")
    x.status, x.paid_at = "paid", utcnow()
    notify(db, x.employee_id, f"Your expense claim '{x.description[:80]}' has been paid", "/expenses")
    audit(db, user, "expense.paid", f"{x.employee.name}: {x.amount} for {x.description}")
    db.commit()
    return to_dict(db, user, x)


@router.delete("/{id}", status_code=204)
def withdraw(id: int, user: CurrentUser, db: DB):
    x = get_or_404(db, m.Expense, id)
    if x.employee_id != user.employee_id:
        raise HTTPException(403, "You can only withdraw your own claims")
    if x.status != "pending":
        raise HTTPException(409, f"This claim is already {x.status}")
    db.delete(x)
    db.commit()
