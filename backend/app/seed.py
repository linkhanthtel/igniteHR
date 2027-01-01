"""Fill an empty database with a demo company:  python -m app.seed"""
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from . import models as m
from .database import SessionLocal, utcnow
from .defaults import add_defaults
from .deps import hash_password
from .routers.payroll import recalculate
from .services import create_tasks, today, tz, working_days

PASSWORD = "demo-password"

# first name, last name, title, department, manager index, years employed, salary
PEOPLE = [
    ("Maya", "Lindqvist", "Head of People", "People", None, 6, 7200),
    ("Daniel", "Okafor", "Chief Executive", "Leadership", None, 8, 12500),
    ("Priya", "Raman", "Engineering Manager", "Engineering", 1, 5, 9400),
    ("Tomas", "Herrera", "Senior Engineer", "Engineering", 2, 4, 7800),
    ("Aisha", "Bello", "Software Engineer", "Engineering", 2, 2, 6100),
    ("Jonas", "Weber", "Software Engineer", "Engineering", 2, 1, 5900),
    ("Mei", "Tanaka", "QA Engineer", "Engineering", 2, 3, 5400),
    ("Lucas", "Moreau", "Product Designer", "Product", 8, 2, 6000),
    ("Sofia", "Petrova", "Head of Product", "Product", 1, 4, 8900),
    ("Ethan", "Walsh", "Product Manager", "Product", 8, 3, 7000),
    ("Grace", "Mbeki", "Sales Director", "Sales", 1, 5, 8600),
    ("Owen", "Clarke", "Account Executive", "Sales", 10, 2, 5200),
    ("Hana", "Yusuf", "Account Executive", "Sales", 10, 1, 5000),
    ("Ravi", "Shah", "Sales Associate", "Sales", 10, 0, 4100),
    ("Elena", "Costa", "Finance Manager", "Finance", 1, 4, 7600),
    ("Noah", "Andersen", "Accountant", "Finance", 14, 3, 5300),
    ("Chloe", "Dubois", "Support Lead", "Support", 1, 3, 5600),
    ("Sam", "Nguyen", "Support Specialist", "Support", 16, 1, 3900),
    ("Fatima", "Rahman", "Support Specialist", "Support", 16, 2, 4000),
    ("Ben", "Kowalski", "HR Specialist", "People", 0, 2, 4800),
]


def seed() -> None:
    rng = random.Random(7)
    with SessionLocal() as db:
        if db.scalar(select(func.count(m.User.id))):
            raise SystemExit("The database already has accounts, so demo data was not added.")
        db.add(m.Company(id=1, name="Northwind Studio", currency="USD", timezone="UTC"))
        add_defaults(db)
        db.add_all([
            m.PayComponent(name="Transport allowance", kind="earning", calc="fixed", value=120),
            m.PayComponent(name="Income tax", kind="deduction", calc="percent", value=15),
            m.PayComponent(name="Pension", kind="deduction", calc="percent", value=5),
            m.PayComponent(name="Health insurance", kind="deduction", calc="fixed", value=85),
        ])
        db.flush()
        now = today(db)
        for year in (now.year - 1, now.year):
            for month, day, name in [(1, 1, "New Year's Day"), (5, 1, "Labour Day"),
                                     (12, 25, "Christmas Day"), (12, 26, "Boxing Day")]:
                db.add(m.Holiday(date=date(year, month, day), name=name))

        departments = {
            n: m.Department(name=n)
            for n in ("Leadership", "People", "Engineering", "Product", "Sales", "Finance", "Support")
        }
        db.add_all(departments.values())
        pw = hash_password(PASSWORD)
        staff: list[m.Employee] = []
        for first, last, title, dept, _, years, pay in PEOPLE:
            hired = now - timedelta(years * 365 + rng.randint(40, 300))
            e = m.Employee(
                first_name=first, last_name=last, job_title=title, department=departments[dept],
                work_email=f"{first}.{last}@example.com".lower(), hire_date=hired,
                employment_type="part_time" if first == "Fatima" else "full_time",
                location=rng.choice(["London", "Lisbon", "Remote"]), phone=f"555-01{len(staff):02d}",
                date_of_birth=date(rng.randint(1975, 2000), rng.randint(1, 12), rng.randint(1, 28)),
                address=f"{rng.randint(1, 90)} Example Street",
                emergency_name=f"{rng.choice(['Alex', 'Robin', 'Jamie'])} {last}",
                emergency_relationship="Family", emergency_phone="555-0199",
                bank_name="Example Bank", bank_account=f"0000{rng.randint(1000, 9999)}",
            )
            e.salaries = [m.Salary(effective_date=hired, amount=pay, reason="Starting salary")]
            if years >= 3:
                raise_date = now - timedelta(rng.randint(200, 400))
                e.salaries.append(m.Salary(
                    effective_date=raise_date, amount=(Decimal(pay) * Decimal("1.06")).quantize(Decimal(1)),
                    reason="Annual review"))
            e.user = m.User(password_hash=pw, must_change_password=False,
                            role="admin" if first == "Maya" else "employee")
            staff.append(e)
        db.add_all(staff)
        db.flush()
        for e, row in zip(staff, PEOPLE):
            e.manager = staff[row[4]] if row[4] is not None else (staff[1] if e is not staff[1] else None)
        left = m.Employee(
            first_name="Victor", last_name="Lang", job_title="Account Executive",
            department=departments["Sales"], work_email="victor.lang@example.com",
            hire_date=now - timedelta(900), termination_date=now - timedelta(70),
            termination_reason="Resigned", manager=staff[10],
        )
        left.salaries = [m.Salary(effective_date=left.hire_date, amount=5100, reason="Starting salary")]
        db.add(left)
        db.flush()
        maya, daniel, priya, tomas, aisha, jonas = staff[:6]
        ravi = staff[13]

        # Leave: past, current and waiting for approval
        types = {t.name: t for t in db.scalars(select(m.LeaveType))}

        def leave(e, start, length, kind="Annual leave", status="approved", reason=None):
            end = min(start + timedelta(length - 1), date(start.year, 12, 31))
            days = len(working_days(db, start, end))
            if days:
                db.add(m.LeaveRequest(
                    employee_id=e.id, leave_type_id=types[kind].id, start_date=start, end_date=end,
                    days=days, status=status, reason=reason,
                    decided_by_id=(e.manager_id or maya.id) if status != "pending" else None,
                    decided_at=utcnow() if status != "pending" else None))

        for e in staff:
            leave(e, now - timedelta(rng.randint(60, 150)), rng.randint(3, 9))
        leave(staff[6], now - timedelta(20), 2, "Sick leave")
        leave(staff[11], now - timedelta(2), 9, reason="Family trip")
        leave(staff[7], now + timedelta(12), 5)
        leave(aisha, now + timedelta(10), 5, status="pending", reason="Visiting family")
        leave(jonas, now + timedelta(24), 3, status="pending")
        leave(staff[12], now + timedelta(17), 8, status="pending", reason="Wedding")
        leave(staff[16], now + timedelta(6), 1, "Personal leave", status="pending")
        db.flush()

        # Attendance for the last six weeks
        zone = tz(db)
        away = {
            (r.employee_id, r.start_date + timedelta(n))
            for r in db.scalars(select(m.LeaveRequest).where(m.LeaveRequest.status == "approved"))
            for n in range((r.end_date - r.start_date).days + 1)
        }
        for day in working_days(db, now - timedelta(42), now - timedelta(1)):
            for e in staff:
                if (e.id, day) in away or rng.random() < 0.02:
                    continue
                start = datetime.combine(day, time(8, 35), zone) + timedelta(
                    minutes=rng.randint(0, 38) + (35 if rng.random() < 0.06 else 0))
                db.add(m.Attendance(
                    employee_id=e.id, date=day, clock_in=start,
                    clock_out=start + timedelta(minutes=rng.randint(480, 545))))

        # Payroll for the last six finished months
        first = now.replace(day=1)
        months = []
        for _ in range(6):
            first = (first - timedelta(1)).replace(day=1)
            months.append(first)
        for n, d in enumerate(reversed(months)):
            run = m.PayrollRun(year=d.year, month=d.month, status="draft")
            db.add(run)
            db.flush()
            recalculate(db, run)
            if n < 5:
                run.status, run.finalized_at, run.paid_at = "paid", utcnow(), utcnow()

        for e, category, text, amount, ago, status in [
            (tomas, "training", "Conference ticket", 420, 25, "paid"),
            (staff[11], "travel", "Train to client meeting", 86.4, 12, "approved"),
            (aisha, "equipment", "USB-C dock", 149, 6, "pending"),
            (staff[12], "meals", "Client lunch", 64.5, 4, "pending"),
            (staff[9], "travel", "Airport taxi", 38, 3, "pending"),
        ]:
            db.add(m.Expense(
                employee_id=e.id, category=category, description=text, amount=Decimal(str(amount)),
                spent_on=now - timedelta(ago), status=status,
                decided_by_id=e.manager_id if status != "pending" else None,
                paid_at=utcnow() if status == "paid" else None))

        # Recruitment
        engineer = m.Job(title="Backend Engineer", department=departments["Engineering"], location="Remote",
                         openings=2, description="Build and run the services behind our product.")
        support = m.Job(title="Support Specialist", department=departments["Support"], location="Lisbon",
                        description="Help customers by email and chat.")
        db.add_all([engineer, support])
        db.flush()
        candidates = []
        for job, first_name, last, stage, source in [
            (engineer, "Ines", "Duarte", "interview", "Referral"),
            (engineer, "Karl", "Nilsen", "screening", "LinkedIn"),
            (engineer, "Amara", "Diallo", "offer", "Careers page"),
            (engineer, "Peter", "Novak", "applied", "LinkedIn"),
            (engineer, "Yuki", "Mori", "applied", "Job board"),
            (engineer, "Dean", "Foster", "rejected", "Job board"),
            (support, "Lola", "Reyes", "applied", "Careers page"),
            (support, "Ivan", "Horvat", "screening", "Referral"),
        ]:
            c = m.Candidate(job_id=job.id, first_name=first_name, last_name=last, stage=stage, source=source,
                            email=f"{first_name}.{last}@example.org".lower())
            candidates.append(c)
        db.add_all(candidates)
        db.flush()
        db.add(m.CandidateNote(candidate_id=candidates[0].id, author_id=maya.id,
                               body="Strong Python background. Available from next month."))
        db.add(m.Interview(candidate_id=candidates[0].id, interviewer_id=priya.id, location="Video call",
                           scheduled_at=datetime.combine(now + timedelta(3), time(14, 0), zone)))
        db.add(m.Interview(candidate_id=candidates[2].id, interviewer_id=priya.id, location="Video call",
                           scheduled_at=datetime.combine(now - timedelta(5), time(11, 0), zone), rating=5,
                           feedback="Clear communicator with solid system design answers."))

        # Performance
        cycle = m.ReviewCycle(name=f"{now.year} performance review", due_date=now + timedelta(45))
        db.add(cycle)
        db.flush()
        for e in staff:
            r = m.Review(cycle_id=cycle.id, employee_id=e.id, reviewer_id=e.manager_id)
            if e in (tomas, staff[6], staff[9]):
                r.self_text, r.self_rating = "Delivered the main projects on time and mentored a colleague.", 4
                r.self_submitted_at = utcnow()
            db.add(r)
        for e, title, progress, due in [
            (aisha, "Cut page load time to under one second", 60, 60),
            (aisha, "Finish the cloud certification", 25, 120),
            (tomas, "Move the billing service to the new platform", 80, 30),
            (staff[11], "Close eight new accounts", 50, 90),
            (priya, "Hire two backend engineers", 40, 75),
        ]:
            db.add(m.Goal(employee_id=e.id, title=title, progress=progress, due_date=now + timedelta(due)))

        create_tasks(db, ravi, "onboarding", now - timedelta(4))
        db.add(m.Announcement(title="Welcome to igniteHR", pinned=True, author_id=maya.id,
                              body="Leave, payslips, expenses and reviews now live in one place.\n"
                                   "Please check that your personal and bank details are correct."))
        db.add(m.Announcement(title="Performance reviews are open", author_id=maya.id,
                              body=f"Complete your self review by {cycle.due_date:%d %B %Y}."))
        db.commit()
    print("Demo company created. Sign in with any of these accounts:")
    for role, e in (("HR admin", maya), ("Manager", priya), ("Employee", aisha)):
        print(f"  {role:9} {e.work_email:28} {PASSWORD}")


if __name__ == "__main__":
    seed()
