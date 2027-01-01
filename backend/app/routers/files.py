"""File uploads and the document library."""
import secrets
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select

from .. import models as m
from ..config import config
from ..deps import (
    DB, AdminUser, CurrentUser, Input, check_exists, get_or_404, is_admin, manages,
)
from ..services import audit, notify, person

router = APIRouter(tags=["Files and documents"])

ALLOWED = {".pdf", ".png", ".jpg", ".jpeg", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt"}


def file_dict(f: m.StoredFile | None) -> dict | None:
    return {"id": f.id, "name": f.name, "size": f.size} if f else None


def own_upload(db, user: m.User, file_id: int | None) -> None:
    """Only the uploader may attach a file, so nobody can gain access by guessing ids."""
    if file_id is None:
        return
    f = db.get(m.StoredFile, file_id)
    if f is None or f.uploaded_by != user.employee_id:
        raise HTTPException(422, "Upload the file again")


@router.post("/files", status_code=201)
def upload(file: UploadFile, user: CurrentUser, db: DB):
    name = Path(file.filename or "file").name[-255:]
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(422, "Use a PDF, image, Word, Excel, CSV or text file")
    limit = config.max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"Files can be up to {config.max_upload_mb} MB")
    if not content:
        raise HTTPException(422, "This file is empty")
    config.upload_dir.mkdir(parents=True, exist_ok=True)
    stored = secrets.token_hex(16) + ext
    (config.upload_dir / stored).write_bytes(content)
    f = m.StoredFile(name=name, stored_name=stored, size=len(content), uploaded_by=user.employee_id)
    db.add(f)
    db.commit()
    return file_dict(f)


def can_read(db, user: m.User, f: m.StoredFile) -> bool:
    if is_admin(user):
        return True
    for d in db.scalars(select(m.Document).where(m.Document.file_id == f.id)):
        if d.employee_id in (None, user.employee_id):
            return True
    for x in db.scalars(select(m.Expense).where(m.Expense.receipt_id == f.id)):
        if x.employee_id == user.employee_id or manages(db, user, x.employee_id):
            return True
    return bool(
        db.scalar(
            select(m.Interview.id).join(m.Candidate)
            .where(m.Candidate.resume_id == f.id, m.Interview.interviewer_id == user.employee_id)
            .limit(1)
        )
    )


@router.get("/files/{id}")
def download(id: int, user: CurrentUser, db: DB):
    f = db.get(m.StoredFile, id)
    if f is None or not can_read(db, user, f):
        raise HTTPException(404, "File not found")
    path = config.upload_dir / f.stored_name
    if not path.exists():
        raise HTTPException(404, "This file is missing from storage")
    # Always an attachment, so an uploaded file never runs inside the app's origin
    return FileResponse(path, filename=f.name, media_type="application/octet-stream")


class DocumentIn(Input):
    title: str = Field(min_length=1, max_length=160)
    category: Literal["policy", "handbook", "form", "contract", "identification", "certificate", "other"]
    employee_id: int | None = None
    expires_on: date | None = None
    file_id: int


@router.get("/documents")
def documents(user: CurrentUser, db: DB, employee_id: int | None = None):
    """Company documents, or the private documents of one employee."""
    query = select(m.Document).order_by(m.Document.title)
    if employee_id is None:
        query = query.where(m.Document.employee_id.is_(None))
    elif employee_id == user.employee_id or is_admin(user):
        query = query.where(m.Document.employee_id == employee_id)
    else:
        raise HTTPException(403, "You cannot see this employee's documents")
    return [
        {
            "id": d.id, "title": d.title, "category": d.category, "file": file_dict(d.file),
            "expires_on": d.expires_on, "employee": person(d.employee), "created_at": d.created_at,
        }
        for d in db.scalars(query)
    ]


@router.post("/documents", status_code=201)
def add_document(data: DocumentIn, user: CurrentUser, db: DB):
    if not is_admin(user) and data.employee_id != user.employee_id:
        raise HTTPException(403, "You can only add documents to your own profile")
    check_exists(db, m.Employee, data.employee_id, "Employee")
    own_upload(db, user, data.file_id)
    d = m.Document(**data.model_dump())
    db.add(d)
    if d.employee_id and d.employee_id != user.employee_id:
        notify(db, d.employee_id, f"HR added a document to your profile: {d.title}", f"/people/{d.employee_id}?tab=documents")
    audit(db, user, "document.create", f"Added document {d.title}")
    db.commit()
    return {"id": d.id}


@router.delete("/documents/{id}", status_code=204)
def delete_document(id: int, user: AdminUser, db: DB):
    d = get_or_404(db, m.Document, id)
    f = d.file
    db.delete(d)
    db.flush()
    used = db.scalar(select(m.Document.id).where(m.Document.file_id == f.id).limit(1)) or db.scalar(
        select(m.Expense.id).where(m.Expense.receipt_id == f.id).limit(1)
    ) or db.scalar(select(m.Candidate.id).where(m.Candidate.resume_id == f.id).limit(1))
    if not used:
        db.delete(f)
    audit(db, user, "document.delete", f"Deleted document {d.title}")
    db.commit()
    if not used:
        (config.upload_dir / f.stored_name).unlink(missing_ok=True)
