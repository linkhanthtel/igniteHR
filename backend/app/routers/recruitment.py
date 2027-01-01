from datetime import date, datetime, time
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import func, select

from .. import models as m
from ..deps import (
    DB, AdminUser, CurrentUser, Email, Input, LongText, Name, Short, check_exists, get_or_404,
    is_admin,
)
from ..services import audit, notify, person, tz
from .employees import EmployeeIn, EmploymentType, create_employee
from .files import file_dict, own_upload

router = APIRouter(prefix="/recruitment", tags=["Recruitment"])

Stage = Literal["applied", "screening", "interview", "offer", "rejected"]


# ---------- Jobs ----------
class JobIn(Input):
    title: Short = Field(min_length=1)
    department_id: int | None = None
    location: Short | None = None
    employment_type: EmploymentType = "full_time"
    openings: int = Field(1, ge=1, le=500)
    description: LongText | None = None
    status: Literal["open", "on_hold", "closed"] = "open"


def job_dict(j: m.Job) -> dict:
    stages: dict[str, int] = {}
    for c in j.candidates:
        stages[c.stage] = stages.get(c.stage, 0) + 1
    return {
        "id": j.id, "title": j.title, "department_id": j.department_id,
        "department": j.department.name if j.department else None, "location": j.location,
        "employment_type": j.employment_type, "openings": j.openings, "description": j.description,
        "status": j.status, "created_at": j.created_at, "stages": stages,
        "candidates": len(j.candidates), "hired": stages.get("hired", 0),
    }


@router.get("/jobs")
def jobs(user: AdminUser, db: DB):
    return [job_dict(j) for j in db.scalars(select(m.Job).order_by(m.Job.id.desc()))]


@router.post("/jobs", status_code=201)
def add_job(data: JobIn, user: AdminUser, db: DB):
    check_exists(db, m.Department, data.department_id, "Department")
    j = m.Job(**data.model_dump())
    db.add(j)
    audit(db, user, "job.create", f"Opened job {j.title}")
    db.commit()
    return job_dict(j)


@router.get("/jobs/{id}")
def get_job(id: int, user: AdminUser, db: DB):
    j = get_or_404(db, m.Job, id)
    people = sorted(j.candidates, key=lambda c: c.id, reverse=True)
    return job_dict(j) | {"people": [candidate_dict(c) for c in people]}


@router.put("/jobs/{id}")
def edit_job(id: int, data: JobIn, user: AdminUser, db: DB):
    j = get_or_404(db, m.Job, id)
    check_exists(db, m.Department, data.department_id, "Department")
    for k, v in data.model_dump().items():
        setattr(j, k, v)
    audit(db, user, "job.update", f"Updated job {j.title}")
    db.commit()
    db.refresh(j)
    return job_dict(j)


# ---------- Candidates ----------
class CandidateIn(Input):
    first_name: Name
    last_name: Name
    email: Email
    phone: Annotated[str, Field(max_length=40)] | None = None
    source: Annotated[str, Field(max_length=60)] | None = None
    resume_id: int | None = None


def candidate_dict(c: m.Candidate) -> dict:
    return {
        "id": c.id, "job_id": c.job_id, "name": c.name, "first_name": c.first_name,
        "last_name": c.last_name, "email": c.email, "phone": c.phone, "source": c.source,
        "stage": c.stage, "created_at": c.created_at, "employee_id": c.employee_id,
    }


def interview_dict(db, i: m.Interview) -> dict:
    local = i.scheduled_at.astimezone(tz(db))
    return {
        "id": i.id, "interviewer": person(i.interviewer), "date": local.date(),
        "time": local.strftime("%H:%M"), "location": i.location,
        "rating": i.rating, "feedback": i.feedback,
    }


@router.post("/jobs/{id}/candidates", status_code=201)
def add_candidate(id: int, data: CandidateIn, user: AdminUser, db: DB):
    j = get_or_404(db, m.Job, id)
    if j.status == "closed":
        raise HTTPException(409, "This job is closed")
    own_upload(db, user, data.resume_id)
    if db.scalar(select(m.Candidate.id).where(m.Candidate.job_id == id, m.Candidate.email == data.email)):
        raise HTTPException(409, "This person has already applied for this job")
    c = m.Candidate(**data.model_dump(), job_id=id, stage="applied")
    db.add(c)
    db.commit()
    return candidate_dict(c)


@router.get("/candidates/{id}")
def get_candidate(id: int, user: AdminUser, db: DB):
    c = get_or_404(db, m.Candidate, id)
    return candidate_dict(c) | {
        "job": {"id": c.job.id, "title": c.job.title, "department_id": c.job.department_id,
                "location": c.job.location, "employment_type": c.job.employment_type},
        "resume": file_dict(c.resume),
        "notes": [
            {"id": n.id, "body": n.body, "author": n.author.name, "created_at": n.created_at}
            for n in c.notes
        ],
        "interviews": [interview_dict(db, i) for i in c.interviews],
    }


class StageIn(Input):
    stage: Stage


def _not_hired(c: m.Candidate) -> None:
    if c.stage == "hired":
        raise HTTPException(409, "This candidate has already been hired")


@router.put("/candidates/{id}/stage")
def move(id: int, data: StageIn, user: AdminUser, db: DB):
    c = get_or_404(db, m.Candidate, id)
    _not_hired(c)
    c.stage = data.stage
    audit(db, user, "candidate.stage", f"Moved {c.name} to {data.stage}")
    db.commit()
    return candidate_dict(c)


@router.delete("/candidates/{id}", status_code=204)
def delete_candidate(id: int, user: AdminUser, db: DB):
    """Permanently erase an applicant, for example after a privacy request."""
    c = get_or_404(db, m.Candidate, id)
    _not_hired(c)
    db.delete(c)
    audit(db, user, "candidate.delete", f"Deleted candidate #{id}")
    resume = c.resume
    if resume:
        db.flush()
        db.delete(resume)
    db.commit()
    if resume:
        from ..config import config

        (config.upload_dir / resume.stored_name).unlink(missing_ok=True)


class NoteIn(Input):
    body: LongText = Field(min_length=1)


@router.post("/candidates/{id}/notes", status_code=201)
def add_note(id: int, data: NoteIn, user: AdminUser, db: DB):
    get_or_404(db, m.Candidate, id)
    n = m.CandidateNote(candidate_id=id, author_id=user.employee_id, body=data.body)
    db.add(n)
    db.commit()
    return {"id": n.id}


@router.post("/candidates/{id}/hire", status_code=201)
def hire(id: int, data: EmployeeIn, user: AdminUser, db: DB):
    """Turn a candidate into an employee with a login and onboarding tasks."""
    c = get_or_404(db, m.Candidate, id)
    _not_hired(c)
    e, password = create_employee(db, user, data, phone=c.phone, personal_email=c.email)
    c.stage, c.employee_id = "hired", e.id
    hired = db.scalar(
        select(func.count(m.Candidate.id)).where(m.Candidate.job_id == c.job_id, m.Candidate.stage == "hired")
    )
    if hired >= c.job.openings:
        c.job.status = "closed"
    db.commit()
    return {"id": e.id, "name": e.name, "work_email": e.work_email, "temporary_password": password}


# ---------- Interviews ----------
class InterviewIn(Input):
    interviewer_id: int
    date: date
    time: time
    location: Annotated[str, Field(max_length=200)] | None = None


@router.post("/candidates/{id}/interviews", status_code=201)
def schedule(id: int, data: InterviewIn, user: AdminUser, db: DB):
    c = get_or_404(db, m.Candidate, id)
    _not_hired(c)
    check_exists(db, m.Employee, data.interviewer_id, "Interviewer")
    i = m.Interview(
        candidate_id=id, interviewer_id=data.interviewer_id, location=data.location,
        scheduled_at=datetime.combine(data.date, data.time, tz(db)),
    )
    db.add(i)
    if c.stage in ("applied", "screening"):
        c.stage = "interview"
    notify(db, data.interviewer_id,
           f"Interview with {c.name} for {c.job.title} on {data.date:%d %b} at {data.time:%H:%M}", "/interviews")
    db.commit()
    return interview_dict(db, i)


@router.delete("/interviews/{id}", status_code=204)
def cancel_interview(id: int, user: AdminUser, db: DB):
    i = get_or_404(db, m.Interview, id)
    notify(db, i.interviewer_id, f"The interview with {i.candidate.name} was cancelled", "/interviews")
    db.delete(i)
    db.commit()


@router.get("/interviews")
def my_interviews(user: CurrentUser, db: DB):
    rows = db.scalars(
        select(m.Interview).where(m.Interview.interviewer_id == user.employee_id)
        .order_by(m.Interview.scheduled_at.desc()).limit(100)
    )
    return [
        interview_dict(db, i) | {
            "candidate": i.candidate.name, "job": i.candidate.job.title,
            "resume": file_dict(i.candidate.resume),
        }
        for i in rows
    ]


class FeedbackIn(Input):
    rating: int = Field(ge=1, le=5)
    feedback: LongText = Field(min_length=1)


@router.put("/interviews/{id}/feedback")
def feedback(id: int, data: FeedbackIn, user: CurrentUser, db: DB):
    i = get_or_404(db, m.Interview, id)
    if i.interviewer_id != user.employee_id and not is_admin(user):
        raise HTTPException(403, "Only the interviewer can add feedback")
    i.rating, i.feedback = data.rating, data.feedback
    db.commit()
    return interview_dict(db, i)
