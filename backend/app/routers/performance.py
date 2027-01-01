from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import select

from .. import models as m
from ..database import utcnow
from ..deps import DB, AdminUser, CurrentUser, Input, LongText, Short, get_or_404, is_admin, manages, scoped
from ..services import audit, employed_filter, notify, person, today

router = APIRouter(prefix="/performance", tags=["Performance"])


# ---------- Cycles ----------
class CycleIn(Input):
    name: Short = Field(min_length=1)
    due_date: date


@router.get("/cycles")
def cycles(user: CurrentUser, db: DB):
    result = []
    for c in db.scalars(select(m.ReviewCycle).order_by(m.ReviewCycle.id.desc())):
        item = {"id": c.id, "name": c.name, "due_date": c.due_date, "status": c.status}
        if is_admin(user):
            reviews = db.scalars(select(m.Review).where(m.Review.cycle_id == c.id)).all()
            item |= {
                "total": len(reviews),
                "self_done": sum(r.self_submitted_at is not None for r in reviews),
                "manager_done": sum(r.manager_submitted_at is not None for r in reviews),
            }
        result.append(item)
    return result


@router.post("/cycles", status_code=201)
def start_cycle(data: CycleIn, user: AdminUser, db: DB):
    """Start a cycle and create a review for every current employee."""
    if data.due_date < today(db):
        raise HTTPException(422, "The due date cannot be in the past")
    c = m.ReviewCycle(**data.model_dump())
    db.add(c)
    db.flush()
    people = db.scalars(
        select(m.Employee).where(employed_filter(db), m.Employee.hire_date <= today(db))
    ).all()
    for e in people:
        db.add(m.Review(cycle_id=c.id, employee_id=e.id, reviewer_id=e.manager_id))
        notify(db, e.id, f"{c.name} has started. Complete your self review by {c.due_date:%d %b %Y}", "/performance")
    audit(db, user, "review_cycle.create", f"Started {c.name} for {len(people)} employees")
    db.commit()
    return {"id": c.id, "reviews": len(people)}


@router.post("/cycles/{id}/close")
def close_cycle(id: int, user: AdminUser, db: DB):
    c = get_or_404(db, m.ReviewCycle, id)
    c.status = "closed"
    audit(db, user, "review_cycle.close", f"Closed {c.name}")
    db.commit()
    return {"id": id}


# ---------- Reviews ----------
def can_review(user, r: m.Review) -> bool:
    """The assigned reviewer writes the review; HR can step in for anyone but themselves."""
    return r.employee_id != user.employee_id and (r.reviewer_id == user.employee_id or is_admin(user))


def review_dict(user, r: m.Review) -> dict:
    own, reviewer = r.employee_id == user.employee_id, can_review(user, r)
    data = {
        "id": r.id, "cycle": r.cycle.name, "cycle_id": r.cycle_id, "due_date": r.cycle.due_date,
        "cycle_status": r.cycle.status, "employee": person(r.employee), "reviewer": person(r.reviewer),
        "self_submitted": r.self_submitted_at is not None,
        "manager_submitted": r.manager_submitted_at is not None,
        "can_self_review": own and r.cycle.status == "open" and not r.self_submitted_at,
        "can_review": reviewer and r.cycle.status == "open" and not r.manager_submitted_at,
    }
    # Each side sees the other's text only once it has been submitted
    if own or r.self_submitted_at:
        data |= {"self_text": r.self_text, "self_rating": r.self_rating}
    if reviewer or r.manager_submitted_at:
        data |= {"manager_text": r.manager_text, "manager_rating": r.manager_rating}
    return data


@router.get("/reviews")
def reviews(user: CurrentUser, db: DB, scope: Literal["mine", "team"] = "mine", cycle_id: int | None = None):
    query = select(m.Review).join(m.Review.employee).order_by(m.Review.cycle_id.desc(), m.Employee.first_name)
    if scope == "mine":
        query = query.where(m.Review.employee_id == user.employee_id)
    elif not is_admin(user):
        query = query.where(m.Review.reviewer_id == user.employee_id)
    if cycle_id:
        query = query.where(m.Review.cycle_id == cycle_id)
    return [review_dict(user, r) for r in db.scalars(query.limit(500))]


class ReviewIn(Input):
    text: LongText
    rating: int | None = Field(None, ge=1, le=5)
    submit: bool = False


@router.put("/reviews/{id}")
def write_review(id: int, data: ReviewIn, user: CurrentUser, db: DB):
    r = get_or_404(db, m.Review, id)
    own = r.employee_id == user.employee_id
    if not own and not can_review(user, r):
        raise HTTPException(403, "You are not the reviewer for this employee")
    if r.cycle.status != "open":
        raise HTTPException(409, "This review cycle is closed")
    if data.submit and (not data.text or data.rating is None):
        raise HTTPException(422, "Write your comments and choose a rating before submitting")
    side = "self" if own else "manager"
    if getattr(r, f"{side}_submitted_at"):
        raise HTTPException(409, "This review has already been submitted")
    setattr(r, f"{side}_text", data.text)
    setattr(r, f"{side}_rating", data.rating)
    if data.submit:
        setattr(r, f"{side}_submitted_at", utcnow())
        if own and r.reviewer_id:
            notify(db, r.reviewer_id, f"{r.employee.name} submitted a self review", "/performance?tab=team")
        elif not own:
            notify(db, r.employee_id, f"Your {r.cycle.name} feedback is ready", "/performance")
    db.commit()
    return review_dict(user, r)


# ---------- Goals ----------
class GoalIn(Input):
    title: str = Field(min_length=1, max_length=200)
    description: LongText | None = None
    due_date: date | None = None
    progress: int = Field(0, ge=0, le=100)
    employee_id: int | None = None


def _goal_access(db, user, employee_id: int) -> None:
    if employee_id != user.employee_id and not manages(db, user, employee_id):
        raise HTTPException(403, "You can only manage goals for yourself and your team")


@router.get("/goals")
def goals(user: CurrentUser, db: DB, scope: Literal["mine", "team"] = "mine"):
    query = scoped(db, user, select(m.Goal), m.Goal.employee_id, scope)
    if scope == "team":
        query = query.join(m.Goal.employee).where(
            employed_filter(db), m.Goal.employee_id != user.employee_id
        )
    return [
        {"id": g.id, "employee": person(g.employee), "title": g.title, "description": g.description,
         "due_date": g.due_date, "progress": g.progress,
         "overdue": g.progress < 100 and g.due_date is not None and g.due_date < today(db)}
        for g in db.scalars(query.order_by(m.Goal.progress == 100, m.Goal.due_date, m.Goal.id))
    ]


@router.post("/goals", status_code=201)
def add_goal(data: GoalIn, user: CurrentUser, db: DB):
    target = data.employee_id or user.employee_id
    get_or_404(db, m.Employee, target)
    _goal_access(db, user, target)
    g = m.Goal(**data.model_dump(exclude={"employee_id"}), employee_id=target)
    db.add(g)
    if target != user.employee_id:
        notify(db, target, f"{user.employee.name} set you a goal: {g.title}", "/performance?tab=goals")
    db.commit()
    return {"id": g.id}


@router.put("/goals/{id}")
def edit_goal(id: int, data: GoalIn, user: CurrentUser, db: DB):
    g = get_or_404(db, m.Goal, id)
    _goal_access(db, user, g.employee_id)
    for k, v in data.model_dump(exclude={"employee_id"}).items():
        setattr(g, k, v)
    db.commit()
    return {"id": id}


@router.delete("/goals/{id}", status_code=204)
def delete_goal(id: int, user: CurrentUser, db: DB):
    g = get_or_404(db, m.Goal, id)
    _goal_access(db, user, g.employee_id)
    db.delete(g)
    db.commit()
