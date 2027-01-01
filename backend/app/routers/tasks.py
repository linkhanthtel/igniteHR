from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import or_, select

from .. import models as m
from ..database import utcnow
from ..deps import DB, CurrentUser, Input, get_or_404, is_admin, manages
from ..services import notify, person, today

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def to_dict(db, user, t: m.Task) -> dict:
    return {
        "id": t.id, "title": t.title, "kind": t.kind, "due_date": t.due_date,
        "employee": person(t.employee), "assignee": person(t.assignee),
        "done": t.done_at is not None, "done_at": t.done_at,
        "overdue": t.done_at is None and t.due_date is not None and t.due_date < today(db),
        "can_complete": can_complete(user, t),
        "can_delete": is_admin(user),
    }


def can_complete(user, t: m.Task) -> bool:
    return t.assignee_id == user.employee_id or is_admin(user)


@router.get("")
def list_tasks(
    user: CurrentUser, db: DB, scope: Literal["mine", "all"] = "mine",
    done: bool = False, employee_id: int | None = None,
):
    """'mine' is work assigned to you (HR admins also get the shared HR tasks)."""
    query = select(m.Task)
    if employee_id:
        if employee_id != user.employee_id and not manages(db, user, employee_id):
            raise HTTPException(403, "You cannot see this employee's tasks")
        query = query.where(m.Task.employee_id == employee_id)
    elif scope == "mine":
        own = m.Task.assignee_id == user.employee_id
        query = query.where(or_(own, m.Task.assignee_id.is_(None)) if is_admin(user) else own)
    elif not is_admin(user):
        raise HTTPException(403, "Only HR admins can see all tasks")
    if not employee_id:
        query = query.where(m.Task.done_at.is_not(None) if done else m.Task.done_at.is_(None))
    order = m.Task.done_at.desc() if done else m.Task.due_date
    return [to_dict(db, user, t) for t in db.scalars(query.order_by(order, m.Task.id).limit(300))]


class TaskIn(Input):
    title: str = Field(min_length=1, max_length=200)
    employee_id: int
    assignee_id: int | None = None
    due_date: date | None = None


@router.post("", status_code=201)
def add_task(data: TaskIn, user: CurrentUser, db: DB):
    get_or_404(db, m.Employee, data.employee_id)
    if data.employee_id != user.employee_id and not manages(db, user, data.employee_id):
        raise HTTPException(403, "You can only add tasks for your team")
    if not is_admin(user):
        if data.assignee_id is None:
            raise HTTPException(422, "Choose who should do this task")
        if data.assignee_id != user.employee_id and not manages(db, user, data.assignee_id):
            raise HTTPException(403, "You can only assign tasks to yourself or your team")
    if data.assignee_id:
        get_or_404(db, m.Employee, data.assignee_id)
    t = m.Task(**data.model_dump(), kind="general")
    db.add(t)
    if t.assignee_id and t.assignee_id != user.employee_id:
        notify(db, t.assignee_id, f"{user.employee.name} assigned you a task: {t.title}", "/tasks")
    db.commit()
    return to_dict(db, user, t)


class DoneIn(Input):
    done: bool


@router.put("/{id}/done")
def set_done(id: int, data: DoneIn, user: CurrentUser, db: DB):
    t = get_or_404(db, m.Task, id)
    if not can_complete(user, t):
        raise HTTPException(403, "This task is assigned to someone else")
    t.done_at = utcnow() if data.done else None
    t.done_by_id = user.employee_id if data.done else None
    db.commit()
    return to_dict(db, user, t)


@router.delete("/{id}", status_code=204)
def delete_task(id: int, user: CurrentUser, db: DB):
    if not is_admin(user):
        raise HTTPException(403, "Only HR admins can delete tasks")
    db.delete(get_or_404(db, m.Task, id))
    db.commit()
