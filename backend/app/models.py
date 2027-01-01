from datetime import date, datetime, time
from datetime import date as Date  # for models that have a column called date
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base, UTCDateTime, utcnow

Money = Numeric(12, 2)
Days = Numeric(6, 2)


def pk():
    return mapped_column(primary_key=True)


def fk(target: str, **kw):
    return mapped_column(ForeignKey(target, **kw), index=True)


class Created:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- Company ----------
class Company(Base):
    """Single row holding company-wide settings."""

    __tablename__ = "company"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    work_days: Mapped[str] = mapped_column(String(20), default="0,1,2,3,4")  # Monday = 0
    work_start: Mapped[time] = mapped_column(default=time(9, 0))
    late_grace_minutes: Mapped[int] = mapped_column(default=15)


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str | None] = mapped_column(String(300))


class Holiday(Base):
    __tablename__ = "holidays"
    id: Mapped[int] = pk()
    date: Mapped[Date] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(String(100))


class Announcement(Created, Base):
    __tablename__ = "announcements"
    id: Mapped[int] = pk()
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    pinned: Mapped[bool] = mapped_column(default=False)
    author_id: Mapped[int] = fk("employees.id")
    author: Mapped["Employee"] = relationship()


# ---------- People ----------
class Employee(Created, Base):
    __tablename__ = "employees"
    id: Mapped[int] = pk()
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    work_email: Mapped[str] = mapped_column(String(200), unique=True)
    job_title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int | None] = fk("departments.id")
    manager_id: Mapped[int | None] = fk("employees.id")
    employment_type: Mapped[str] = mapped_column(String(20), default="full_time")
    location: Mapped[str | None] = mapped_column(String(120))
    hire_date: Mapped[date]
    probation_end: Mapped[date | None]
    termination_date: Mapped[date | None]  # last working day
    termination_reason: Mapped[str | None] = mapped_column(String(300))

    phone: Mapped[str | None] = mapped_column(String(40))
    personal_email: Mapped[str | None] = mapped_column(String(200))
    date_of_birth: Mapped[date | None]
    gender: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(String(300))
    emergency_name: Mapped[str | None] = mapped_column(String(120))
    emergency_relationship: Mapped[str | None] = mapped_column(String(60))
    emergency_phone: Mapped[str | None] = mapped_column(String(40))
    bank_name: Mapped[str | None] = mapped_column(String(120))
    bank_account: Mapped[str | None] = mapped_column(String(60))
    tax_id: Mapped[str | None] = mapped_column(String(60))

    department: Mapped[Department | None] = relationship()
    manager: Mapped["Employee | None"] = relationship(remote_side=[id])
    user: Mapped["User | None"] = relationship(back_populates="employee")
    salaries: Mapped[list["Salary"]] = relationship(
        order_by="Salary.effective_date", back_populates="employee"
    )

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def code(self) -> str:
        return f"EMP-{self.id:04d}"


class User(Created, Base):
    """Login account. The employee's work email is the username."""

    __tablename__ = "users"
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), default="employee")  # admin | employee
    is_active: Mapped[bool] = mapped_column(default=True)
    must_change_password: Mapped[bool] = mapped_column(default=True)
    token_version: Mapped[int] = mapped_column(default=0)
    failed_logins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_login: Mapped[datetime | None] = mapped_column(UTCDateTime)
    employee: Mapped[Employee] = relationship(back_populates="user")


class Salary(Created, Base):
    """Monthly base salary, effective from a date. History is never overwritten."""

    __tablename__ = "salaries"
    __table_args__ = (UniqueConstraint("employee_id", "effective_date"),)
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = fk("employees.id")
    effective_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str | None] = mapped_column(String(200))
    employee: Mapped[Employee] = relationship(back_populates="salaries")


# ---------- Files ----------
class StoredFile(Created, Base):
    __tablename__ = "files"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(80))
    size: Mapped[int]
    uploaded_by: Mapped[int] = fk("employees.id")


class Document(Created, Base):
    """Company-wide when employee_id is empty, otherwise private to that employee."""

    __tablename__ = "documents"
    id: Mapped[int] = pk()
    title: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(40))
    employee_id: Mapped[int | None] = fk("employees.id")
    file_id: Mapped[int] = fk("files.id")
    expires_on: Mapped[date | None]
    employee: Mapped[Employee | None] = relationship()
    file: Mapped[StoredFile] = relationship()


# ---------- Time ----------
class Attendance(Base):
    __tablename__ = "attendance"
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = fk("employees.id")
    date: Mapped[Date] = mapped_column(index=True)
    clock_in: Mapped[datetime] = mapped_column(UTCDateTime)
    clock_out: Mapped[datetime | None] = mapped_column(UTCDateTime)
    note: Mapped[str | None] = mapped_column(String(200))
    edited_by_id: Mapped[int | None] = fk("employees.id")
    employee: Mapped[Employee] = relationship(foreign_keys=[employee_id])


class LeaveType(Base):
    __tablename__ = "leave_types"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(80), unique=True)
    days_per_year: Mapped[Decimal | None] = mapped_column(Days)  # empty = no limit
    carry_over_max: Mapped[Decimal] = mapped_column(Days, default=0)
    paid: Mapped[bool] = mapped_column(default=True)
    active: Mapped[bool] = mapped_column(default=True)


class LeaveAdjustment(Created, Base):
    __tablename__ = "leave_adjustments"
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = fk("employees.id")
    leave_type_id: Mapped[int] = fk("leave_types.id")
    year: Mapped[int]
    days: Mapped[Decimal] = mapped_column(Days)
    kind: Mapped[str] = mapped_column(String(20), default="manual")  # manual | carry_over
    reason: Mapped[str | None] = mapped_column(String(200))


class LeaveRequest(Created, Base):
    __tablename__ = "leave_requests"
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = fk("employees.id")
    leave_type_id: Mapped[int] = fk("leave_types.id")
    start_date: Mapped[date] = mapped_column(index=True)
    end_date: Mapped[date]
    half_day: Mapped[bool] = mapped_column(default=False)
    days: Mapped[Decimal] = mapped_column(Days)
    reason: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    decided_by_id: Mapped[int | None] = fk("employees.id")
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    decision_note: Mapped[str | None] = mapped_column(String(500))
    employee: Mapped[Employee] = relationship(foreign_keys=[employee_id])
    decided_by: Mapped[Employee | None] = relationship(foreign_keys=[decided_by_id])
    leave_type: Mapped[LeaveType] = relationship()


# ---------- Pay ----------
class PayComponent(Base):
    """Recurring earning or deduction applied to every payslip."""

    __tablename__ = "pay_components"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(20))  # earning | deduction
    calc: Mapped[str] = mapped_column(String(20))  # percent | fixed
    value: Mapped[Decimal] = mapped_column(Money)
    active: Mapped[bool] = mapped_column(default=True)


class PayrollRun(Created, Base):
    __tablename__ = "payroll_runs"
    __table_args__ = (UniqueConstraint("year", "month"),)
    id: Mapped[int] = pk()
    year: Mapped[int]
    month: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | finalized | paid
    finalized_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    payslips: Mapped[list["Payslip"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class Payslip(Base):
    __tablename__ = "payslips"
    __table_args__ = (UniqueConstraint("run_id", "employee_id"),)
    id: Mapped[int] = pk()
    run_id: Mapped[int] = fk("payroll_runs.id")
    employee_id: Mapped[int] = fk("employees.id")
    base_salary: Mapped[Decimal] = mapped_column(Money, default=0)
    working_days: Mapped[Decimal] = mapped_column(Days, default=0)
    paid_days: Mapped[Decimal] = mapped_column(Days, default=0)
    gross: Mapped[Decimal] = mapped_column(Money, default=0)
    deductions: Mapped[Decimal] = mapped_column(Money, default=0)
    net: Mapped[Decimal] = mapped_column(Money, default=0)
    run: Mapped[PayrollRun] = relationship(back_populates="payslips")
    employee: Mapped[Employee] = relationship()
    lines: Mapped[list["PayslipLine"]] = relationship(
        cascade="all, delete-orphan", order_by="(PayslipLine.manual, PayslipLine.id)"
    )


class PayslipLine(Base):
    __tablename__ = "payslip_lines"
    id: Mapped[int] = pk()
    payslip_id: Mapped[int] = fk("payslips.id")
    label: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal] = mapped_column(Money)
    manual: Mapped[bool] = mapped_column(default=False)


class Expense(Created, Base):
    __tablename__ = "expenses"
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = fk("employees.id")
    category: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(300))
    amount: Mapped[Decimal] = mapped_column(Money)
    spent_on: Mapped[date]
    receipt_id: Mapped[int | None] = fk("files.id")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    decided_by_id: Mapped[int | None] = fk("employees.id")
    decision_note: Mapped[str | None] = mapped_column(String(500))
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    employee: Mapped[Employee] = relationship(foreign_keys=[employee_id])
    decided_by: Mapped[Employee | None] = relationship(foreign_keys=[decided_by_id])
    receipt: Mapped[StoredFile | None] = relationship()


# ---------- Recruitment ----------
class Job(Created, Base):
    __tablename__ = "jobs"
    id: Mapped[int] = pk()
    title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int | None] = fk("departments.id")
    location: Mapped[str | None] = mapped_column(String(120))
    employment_type: Mapped[str] = mapped_column(String(20), default="full_time")
    openings: Mapped[int] = mapped_column(default=1)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | on_hold | closed
    department: Mapped[Department | None] = relationship()
    candidates: Mapped[list["Candidate"]] = relationship(back_populates="job")


class Candidate(Created, Base):
    __tablename__ = "candidates"
    id: Mapped[int] = pk()
    job_id: Mapped[int] = fk("jobs.id")
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(40))
    source: Mapped[str | None] = mapped_column(String(60))
    stage: Mapped[str] = mapped_column(String(20), default="applied")
    resume_id: Mapped[int | None] = fk("files.id")
    employee_id: Mapped[int | None] = fk("employees.id")  # set once hired
    job: Mapped[Job] = relationship(back_populates="candidates")
    resume: Mapped[StoredFile | None] = relationship()
    notes: Mapped[list["CandidateNote"]] = relationship(
        cascade="all, delete-orphan", order_by="CandidateNote.id.desc()"
    )
    interviews: Mapped[list["Interview"]] = relationship(
        cascade="all, delete-orphan", order_by="Interview.scheduled_at", back_populates="candidate"
    )

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class CandidateNote(Created, Base):
    __tablename__ = "candidate_notes"
    id: Mapped[int] = pk()
    candidate_id: Mapped[int] = fk("candidates.id")
    author_id: Mapped[int] = fk("employees.id")
    body: Mapped[str] = mapped_column(Text)
    author: Mapped[Employee] = relationship()


class Interview(Base):
    __tablename__ = "interviews"
    id: Mapped[int] = pk()
    candidate_id: Mapped[int] = fk("candidates.id")
    interviewer_id: Mapped[int] = fk("employees.id")
    scheduled_at: Mapped[datetime] = mapped_column(UTCDateTime)
    location: Mapped[str | None] = mapped_column(String(200))
    rating: Mapped[int | None]
    feedback: Mapped[str | None] = mapped_column(Text)
    candidate: Mapped[Candidate] = relationship(back_populates="interviews")
    interviewer: Mapped[Employee] = relationship()


# ---------- Performance ----------
class ReviewCycle(Created, Base):
    __tablename__ = "review_cycles"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120))
    due_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | closed


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("cycle_id", "employee_id"),)
    id: Mapped[int] = pk()
    cycle_id: Mapped[int] = fk("review_cycles.id")
    employee_id: Mapped[int] = fk("employees.id")
    reviewer_id: Mapped[int | None] = fk("employees.id")
    self_text: Mapped[str | None] = mapped_column(Text)
    self_rating: Mapped[int | None]
    self_submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    manager_text: Mapped[str | None] = mapped_column(Text)
    manager_rating: Mapped[int | None]
    manager_submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cycle: Mapped[ReviewCycle] = relationship()
    employee: Mapped[Employee] = relationship(foreign_keys=[employee_id])
    reviewer: Mapped[Employee | None] = relationship(foreign_keys=[reviewer_id])


class Goal(Created, Base):
    __tablename__ = "goals"
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = fk("employees.id")
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    due_date: Mapped[date | None]
    progress: Mapped[int] = mapped_column(default=0)
    employee: Mapped[Employee] = relationship()


# ---------- Onboarding and offboarding ----------
class TaskTemplate(Base):
    __tablename__ = "task_templates"
    id: Mapped[int] = pk()
    kind: Mapped[str] = mapped_column(String(20))  # onboarding | offboarding
    title: Mapped[str] = mapped_column(String(200))
    assignee: Mapped[str] = mapped_column(String(20))  # employee | manager | hr
    offset_days: Mapped[int] = mapped_column(default=0)  # from start date or last day


class Task(Created, Base):
    __tablename__ = "tasks"
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = fk("employees.id")  # who the task is about
    assignee_id: Mapped[int | None] = fk("employees.id")  # empty = any HR admin
    kind: Mapped[str] = mapped_column(String(20), default="general")
    title: Mapped[str] = mapped_column(String(200))
    due_date: Mapped[date | None]
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    done_by_id: Mapped[int | None] = fk("employees.id")
    employee: Mapped[Employee] = relationship(foreign_keys=[employee_id])
    assignee: Mapped[Employee | None] = relationship(foreign_keys=[assignee_id])


# ---------- System ----------
class Notification(Created, Base):
    __tablename__ = "notifications"
    id: Mapped[int] = pk()
    employee_id: Mapped[int] = fk("employees.id")
    message: Mapped[str] = mapped_column(String(300))
    link: Mapped[str | None] = mapped_column(String(200))
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class AuditLog(Created, Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = pk()
    actor_id: Mapped[int | None] = fk("employees.id")
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(500))
    actor: Mapped[Employee | None] = relationship()
