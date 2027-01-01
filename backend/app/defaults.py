"""Starting configuration for a new company. Everything here is editable in Settings."""
from sqlalchemy.orm import Session

from . import models as m


def add_defaults(db: Session) -> None:
    db.add_all(
        [
            m.LeaveType(name="Annual leave", days_per_year=20, carry_over_max=5),
            m.LeaveType(name="Sick leave", days_per_year=10),
            m.LeaveType(name="Personal leave", days_per_year=3),
            m.LeaveType(name="Parental leave", days_per_year=60),
            m.LeaveType(name="Unpaid leave", days_per_year=None, paid=False),
        ]
    )
    templates = [
        ("onboarding", "Prepare laptop and accounts", "hr", -3),
        ("onboarding", "Collect signed contract and ID documents", "hr", 0),
        ("onboarding", "Complete personal, bank and emergency details", "employee", 1),
        ("onboarding", "Read the company policies", "employee", 5),
        ("onboarding", "Hold a welcome meeting and agree first goals", "manager", 5),
        ("onboarding", "30-day check-in", "manager", 30),
        ("offboarding", "Hand over ongoing work", "employee", -3),
        ("offboarding", "Collect laptop, keys and access cards", "hr", 0),
        ("offboarding", "Hold an exit interview", "hr", -1),
        ("offboarding", "Remove access to external systems", "hr", 0),
    ]
    db.add_all(m.TaskTemplate(kind=k, title=t, assignee=a, offset_days=o) for k, t, a, o in templates)
