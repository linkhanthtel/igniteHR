from datetime import date, timedelta

from .conftest import PASSWORD, Api

YEAR = date.today().year
NEXT = YEAR + 1


def first_monday(year, month):
    d = date(year, month, 1)
    return d + timedelta((7 - d.weekday()) % 7)


def leave(api, start, end=None, type_id=1, expect=None, **kw):
    return api.post("/leave/requests", {
        "leave_type_id": type_id, "start_date": str(start), "end_date": str(end or start), **kw,
    }, expect)


def remaining(api, year, type_id=1, **kw):
    return next(b for b in api.get("/leave/balances", year=year, **kw) if b["leave_type_id"] == type_id)["remaining"]


# ---------- Accounts ----------
def test_setup_only_once(admin):
    assert admin.get("/auth/status") == {"needs_setup": False}
    admin.post("/auth/setup", {
        "company_name": "X", "currency": "USD", "timezone": "UTC", "first_name": "A",
        "last_name": "B", "email": "x@example.com", "password": PASSWORD,
    }, expect=409)


def test_anonymous_is_rejected(admin):
    for path in ("/employees", "/dashboard", "/payroll/runs", "/files/1", "/auth/me"):
        Api().get(path, expect=401)


def test_every_api_route_requires_sign_in(admin):
    public = {"/api/auth/status", "/api/auth/setup", "/api/auth/login", "/api/auth/logout", "/api/health"}
    spec = Api().http.get("/api/openapi.json").json()
    anon = Api()
    checked = 0
    for path, methods in spec["paths"].items():
        if path in public:
            continue
        for method in methods:
            url = path.replace("{id}", "1").replace("{salary_id}", "1").replace("{line_id}", "1")
            r = anon.http.request(method, url)
            assert r.status_code == 401, f"{method} {path} returned {r.status_code}"
            checked += 1
    assert checked > 80


def test_temporary_password_must_be_changed(admin):
    made = admin.post("/employees", {
        "first_name": "New", "last_name": "P", "work_email": "New@Example.com", "job_title": "X",
        "hire_date": "2024-01-01"})
    api = Api()
    me = api.post("/auth/login", {"email": "new@example.com", "password": made["temporary_password"]})
    assert me["must_change_password"]
    api.get("/employees", expect=403)
    api.post("/auth/password", {"current_password": made["temporary_password"], "new_password": PASSWORD})
    api.get("/employees")


def test_lockout_after_failed_logins(admin):
    api = Api()
    for _ in range(5):
        api.post("/auth/login", {"email": "ada@example.com", "password": "wrong"}, expect=401)
    api.post("/auth/login", {"email": "ada@example.com", "password": PASSWORD}, expect=429)


def test_reset_password_ends_sessions(admin, hire):
    bob = hire("bob")
    bob.get("/auth/me")
    admin.post(f"/employees/{bob.id}/reset-password")
    bob.get("/auth/me", expect=401)


def test_last_admin_is_protected(admin):
    admin.put(f"/employees/{admin.id}/account", {"role": "employee", "is_active": True}, expect=409)
    admin.post(f"/employees/{admin.id}/terminate", {"last_day": str(date.today())}, expect=409)


# ---------- People ----------
def test_private_fields_are_hidden(admin, hire):
    boss = hire("boss")
    bob, eve = hire("bob", boss, salary=3000), hire("eve")
    bob.patch(f"/employees/{bob.id}", {"bank_account": "123", "address": "Home"})
    for viewer in (boss, eve):
        seen = viewer.get(f"/employees/{bob.id}")
        assert not {"salary", "bank_account", "address", "date_of_birth"} & set(seen)
    assert "hire_date" in boss.get(f"/employees/{bob.id}")
    assert "hire_date" not in eve.get(f"/employees/{bob.id}")
    assert bob.get(f"/employees/{bob.id}")["salary"] == 3000
    assert admin.get(f"/employees/{bob.id}")["bank_account"] == "123"


def test_employee_cannot_edit_job_or_others(admin, hire):
    bob, eve = hire("bob"), hire("eve")
    bob.patch(f"/employees/{bob.id}", {"job_title": "CEO"}, expect=403)
    bob.patch(f"/employees/{eve.id}", {"phone": "1"}, expect=403)
    bob.post("/employees", {}, expect=403)
    bob.put(f"/employees/{bob.id}/account", {"role": "admin", "is_active": True}, expect=403)


def test_reporting_loop_is_rejected(admin, hire):
    boss = hire("boss")
    mid = hire("mid", boss)
    low = hire("low", mid)
    admin.patch(f"/employees/{boss.id}", {"manager_id": low.id}, expect=422)
    admin.patch(f"/employees/{boss.id}", {"manager_id": boss.id}, expect=422)


def test_termination(admin, hire):
    boss = hire("boss")
    mid = hire("mid", boss)
    low = hire("low", mid)
    request = leave(mid, first_monday(NEXT, 3))
    yesterday = str(date.today() - timedelta(1))
    admin.post(f"/employees/{mid.id}/terminate", {"last_day": yesterday, "reason": "Moved"})
    mid.get("/auth/me", expect=401)
    assert admin.get(f"/employees/{low.id}")["manager_id"] == boss.id
    past = admin.get("/leave/requests", scope="team", employee_id=mid.id)["items"]
    assert past[0]["id"] == request["id"] and past[0]["status"] == "cancelled"
    assert any(t["kind"] == "offboarding" for t in admin.get("/tasks", employee_id=mid.id))
    low.get(f"/employees/{mid.id}", expect=404)
    admin.post(f"/employees/{mid.id}/reinstate")
    mid.get("/auth/me")


# ---------- Leave ----------
def test_leave_days_skip_weekends_and_holidays(admin, hire):
    bob = hire("bob")
    monday = first_monday(NEXT, 3)
    admin.post("/holidays", {"date": str(monday + timedelta(1)), "name": "Holiday"})
    assert leave(bob, monday, monday + timedelta(7))["days"] == 5
    assert remaining(bob, NEXT) == 15
    leave(bob, monday + timedelta(2), expect=409)  # overlap
    leave(bob, monday + timedelta(12), expect=422)  # Saturday


def test_half_day_and_limits(admin, hire):
    bob = hire("bob")
    monday = first_monday(NEXT, 5)
    assert leave(bob, monday, half_day=True)["days"] == 0.5
    leave(bob, monday + timedelta(7), monday + timedelta(40), expect=422)  # over balance
    assert leave(bob, monday + timedelta(7), monday + timedelta(40), type_id=5)["days"] > 20  # unlimited


def test_leave_approval_chain(admin, hire):
    boss = hire("boss")
    bob, eve = hire("bob", boss), hire("eve")
    monday = first_monday(NEXT, 3)
    r = leave(bob, monday)
    decision = {"decision": "approved"}
    bob.post(f"/leave/requests/{r['id']}/decision", decision, expect=403)
    eve.post(f"/leave/requests/{r['id']}/decision", decision, expect=403)
    assert boss.get("/notifications")["unread"] >= 1
    boss.post(f"/leave/requests/{r['id']}/decision", decision)
    boss.post(f"/leave/requests/{r['id']}/decision", {"decision": "rejected"}, expect=409)
    bob.post(f"/leave/requests/{r['id']}/cancel")
    assert remaining(bob, NEXT) == 20
    assert eve.get("/leave/requests", scope="team")["total"] == 0
    eve.get("/leave/balances", employee_id=bob.id, expect=403)


def test_joiners_get_a_share_of_leave(admin, hire):
    bob = hire("bob", hire_date=f"{YEAR}-07-01", sign_in=False)
    assert remaining(admin, YEAR, employee_id=bob.id) == 10


def test_carry_over_is_capped_and_repeatable(admin, hire):
    bob = hire("bob")
    for _ in range(2):
        admin.post("/leave/carry-over", {"from_year": YEAR - 1})
        assert remaining(bob, YEAR) == 25
    admin.post("/leave/carry-over", {"from_year": YEAR}, expect=422)


# ---------- Attendance ----------
def test_clock_in_and_out(admin, hire):
    bob = hire("bob")
    bob.post("/attendance/clock-out", expect=409)
    bob.post("/attendance/clock-in")
    bob.post("/attendance/clock-in", expect=409)
    assert bob.get("/attendance/today")["clocked_in"]
    bob.post("/attendance/clock-out")
    assert len(bob.get("/attendance/today")["entries"]) == 1


def test_attendance_corrections(admin, hire):
    boss = hire("boss")
    bob = hire("bob", boss)
    day = str(date.today() - timedelta(3))
    entry = {"employee_id": bob.id, "date": day, "clock_in": "09:00", "clock_out": "17:30"}
    bob.post("/attendance", entry, expect=403)
    made = boss.post("/attendance", entry)
    assert made["hours"] == 8.5 and made["edited"]
    boss.post("/attendance", entry | {"clock_in": "17:00", "clock_out": "18:00"}, expect=409)
    night = entry | {"clock_in": "22:00", "clock_out": "06:00"}
    assert boss.post("/attendance", night)["hours"] == 8
    boss.post("/attendance", entry | {"date": str(date.today() + timedelta(2))}, expect=422)


# ---------- Payroll ----------
def run_payroll(admin, month=3):
    return admin.post("/payroll/runs", {"year": YEAR - 1, "month": month})


def payslip(admin, run, api):
    slips = admin.get(f"/payroll/runs/{run['id']}")["payslips"]
    return admin.get(f"/payroll/payslips/{next(s['id'] for s in slips if s['employee']['id'] == api.id)}")


def test_payroll_calculation(admin, hire):
    bob = hire("bob", salary=4000)
    admin.post("/payroll/components", {"name": "Transport", "kind": "earning", "calc": "fixed", "value": 100})
    admin.post("/payroll/components", {"name": "Income tax", "kind": "deduction", "calc": "percent", "value": 10})
    run = run_payroll(admin)
    s = payslip(admin, run, bob)
    assert (s["gross"], s["deductions"], s["net"]) == (4100, 410, 3690)
    # A manual bonus is taxed and survives a recalculation
    admin.post(f"/payroll/payslips/{s['id']}/lines", {"label": "Bonus", "kind": "earning", "amount": 500})
    admin.post(f"/payroll/runs/{run['id']}/recalculate")
    s = payslip(admin, run, bob)
    assert (s["gross"], s["deductions"], s["net"]) == (4600, 460, 4140)
    assert [x["person"] if "person" in x else x["name"] for x in
            admin.get(f"/payroll/runs/{run['id']}")["missing_salary"]] == []


def test_payroll_proration(admin, hire):
    start = first_monday(YEAR - 1, 3) + timedelta(7)
    bob = hire("bob", hire_date=str(start), salary=4000)
    s = payslip(admin, run_payroll(admin), bob)
    assert s["paid_days"] < s["working_days"]
    assert s["gross"] == round(4000 * s["paid_days"] / s["working_days"], 2)


def test_unpaid_leave_and_raise(admin, hire):
    bob = hire("bob", salary=4000)
    monday = first_monday(YEAR - 1, 3)
    r = leave(admin, monday, monday + timedelta(1), type_id=5, employee_id=bob.id)
    admin.post(f"/leave/requests/{r['id']}/decision", {"decision": "approved"})
    s = payslip(admin, run_payroll(admin), bob)
    assert s["working_days"] - s["paid_days"] == 2
    assert abs(s["gross"] - 4000 * s["paid_days"] / s["working_days"]) < 0.02
    admin.post(f"/employees/{bob.id}/salary", {"amount": 5000, "effective_date": f"{YEAR - 1}-04-01"})
    assert payslip(admin, run_payroll(admin, 4), bob)["gross"] == 5000


def test_payslip_visibility_and_locking(admin, hire):
    bob, eve = hire("bob", salary=4000), hire("eve", salary=4000)
    run = run_payroll(admin)
    s = payslip(admin, run, bob)
    bob.get(f"/payroll/payslips/{s['id']}", expect=404)  # still a draft
    assert bob.get("/payroll/payslips") == []
    admin.post(f"/payroll/runs/{run['id']}/finalize")
    bob.get(f"/payroll/payslips/{s['id']}")
    eve.get(f"/payroll/payslips/{s['id']}", expect=404)
    bob.get("/payroll/runs", expect=403)
    admin.post(f"/payroll/payslips/{s['id']}/lines", {"label": "x", "kind": "earning", "amount": 1}, expect=409)
    admin.delete(f"/payroll/runs/{run['id']}", expect=409)
    admin.post(f"/payroll/runs/{run['id']}/paid")
    admin.post(f"/payroll/runs/{run['id']}/reopen", expect=409)


# ---------- Expenses and files ----------
def test_expense_flow_and_receipt_access(admin, hire):
    boss = hire("boss")
    bob, eve = hire("bob", boss), hire("eve")
    receipt = bob.upload("receipt.pdf")
    claim = {"category": "travel", "description": "Taxi", "amount": 20.5,
             "spent_on": str(date.today() - timedelta(2)), "receipt_id": receipt["id"]}
    eve.post("/expenses", claim, expect=422)  # somebody else's upload
    x = bob.post("/expenses", claim)
    boss.get(f"/files/{receipt['id']}")
    eve.get(f"/files/{receipt['id']}", expect=404)
    bob.post(f"/expenses/{x['id']}/decision", {"decision": "approved"}, expect=403)
    boss.post(f"/expenses/{x['id']}/decision", {"decision": "approved"})
    boss.post(f"/expenses/{x['id']}/paid", expect=403)
    assert admin.post(f"/expenses/{x['id']}/paid")["status"] == "paid"


def test_uploads_and_documents(admin, hire):
    bob, eve = hire("bob"), hire("eve")
    bob.upload("virus.html", expect=422)
    bob.upload("empty.pdf", b"", expect=422)
    f = admin.upload("contract.pdf")
    d = admin.post("/documents", {"title": "Contract", "category": "contract", "employee_id": bob.id, "file_id": f["id"]})
    bob.get(f"/files/{f['id']}")
    eve.get(f"/files/{f['id']}", expect=404)
    eve.get("/documents", employee_id=bob.id, expect=403)
    bob.post("/documents", {"title": "Policy", "category": "policy", "file_id": f["id"]}, expect=403)
    admin.delete(f"/documents/{d['id']}")
    admin.get(f"/files/{f['id']}", expect=404)


# ---------- Recruitment, performance and tasks ----------
def test_hiring_a_candidate(admin, hire):
    bob = hire("bob")
    job = admin.post("/recruitment/jobs", {"title": "Designer"})
    c = admin.post(f"/recruitment/jobs/{job['id']}/candidates",
                   {"first_name": "Cy", "last_name": "New", "email": "cy@example.com"})
    i = admin.post(f"/recruitment/candidates/{c['id']}/interviews",
                   {"interviewer_id": bob.id, "date": str(date.today()), "time": "10:00"})
    assert bob.get("/recruitment/interviews")[0]["time"] == "10:00"
    bob.put(f"/recruitment/interviews/{i['id']}/feedback", {"rating": 4, "feedback": "Good"})
    bob.get(f"/recruitment/candidates/{c['id']}", expect=403)
    made = admin.post(f"/recruitment/candidates/{c['id']}/hire", {
        "first_name": "Cy", "last_name": "New", "work_email": "cy.new@example.com",
        "job_title": "Designer", "hire_date": str(date.today()), "monthly_salary": 3000})
    assert admin.get(f"/recruitment/jobs/{job['id']}")["status"] == "closed"
    assert admin.get("/tasks", employee_id=made["id"])
    admin.put(f"/recruitment/candidates/{c['id']}/stage", {"stage": "offer"}, expect=409)


def test_review_drafts_stay_private(admin, hire):
    boss = hire("boss")
    bob, eve = hire("bob", boss), hire("eve")
    admin.post("/performance/cycles", {"name": "Mid-year", "due_date": str(date.today() + timedelta(30))})
    r = bob.get("/performance/reviews")[0]
    bob.put(f"/performance/reviews/{r['id']}", {"text": "draft", "rating": 3})
    assert "self_text" not in boss.get("/performance/reviews", scope="team")[0]
    bob.put(f"/performance/reviews/{r['id']}", {"text": "done", "rating": 4, "submit": True})
    bob.put(f"/performance/reviews/{r['id']}", {"text": "edit", "rating": 4}, expect=409)
    boss.put(f"/performance/reviews/{r['id']}", {"text": "ok", "rating": 4})
    assert "manager_text" not in bob.get("/performance/reviews")[0]
    boss.put(f"/performance/reviews/{r['id']}", {"text": "great", "rating": 5, "submit": True})
    assert bob.get("/performance/reviews")[0]["manager_rating"] == 5
    eve.put(f"/performance/reviews/{r['id']}", {"text": "x", "rating": 1}, expect=403)


def test_goals_and_tasks_scope(admin, hire):
    boss = hire("boss")
    bob, eve = hire("bob", boss), hire("eve")
    g = boss.post("/performance/goals", {"title": "Ship it", "employee_id": bob.id})
    bob.put(f"/performance/goals/{g['id']}", {"title": "Ship it", "progress": 50})
    eve.put(f"/performance/goals/{g['id']}", {"title": "No"}, expect=403)
    t = boss.post("/tasks", {"title": "Do it", "employee_id": bob.id, "assignee_id": bob.id})
    eve.put(f"/tasks/{t['id']}/done", {"done": True}, expect=403)
    assert bob.put(f"/tasks/{t['id']}/done", {"done": True})["done"]


# ---------- Dashboard, reports and exports ----------
def test_dashboard_and_reports(admin, hire):
    boss = hire("boss", salary=100)
    bob = hire("bob", boss)
    assert "team" not in bob.get("/dashboard")
    assert boss.get("/dashboard")["team"]["headcount"] == 1
    assert "departments" in admin.get("/dashboard")
    bob.get("/reports", year=YEAR, expect=403)
    assert admin.get("/reports", year=YEAR)["headcount"] == 3
    span = {"start": f"{YEAR}-01-01", "end": f"{YEAR}-12-31"}
    for path, params in [("/employees/export", {}), ("/reports/leave-balances", {"year": YEAR}),
                         ("/reports/attendance-summary", span), ("/attendance/export", span)]:
        assert "ID" in admin.get(path, **params).text


def test_csv_cannot_contain_formulas(admin, hire):
    bob = hire("bob")
    bob.patch(f"/employees/{bob.id}", {"phone": "=1+1"})
    assert "'=1+1" in admin.get("/employees/export").text


def test_settings_are_admin_only(admin, hire):
    bob = hire("bob")
    company = bob.get("/company")
    bob.put("/company", company, expect=403)
    admin.put("/company", company | {"timezone": "Mars/Base"}, expect=422)
    assert admin.put("/company", company | {"currency": "EUR"})["currency"] == "EUR"
    assert bob.get("/employees/org-chart") and bob.get("/holidays", year=YEAR) == []
    bob.get("/audit-log", expect=403)
    assert admin.get("/audit-log")["total"] > 0


# ---------- Charts ----------
def test_report_months_and_department_filter(admin, hire):
    sales = admin.post("/departments", {"name": "Sales"})["id"]
    bob = hire("bob", salary=1000, sign_in=False)
    hire("eve", salary=3000, sign_in=False)
    admin.patch(f"/employees/{bob.id}", {"department_id": sales})
    run = run_payroll(admin)
    assert all(x["net"] == 0 for x in admin.get("/reports", year=YEAR - 1)["months"])  # drafts do not count
    admin.post(f"/payroll/runs/{run['id']}/finalize")
    everyone = admin.get("/reports", year=YEAR - 1)
    assert len(everyone["months"]) == 12 and everyone["months"][2]["net"] == 4000
    only_sales = admin.get("/reports", year=YEAR - 1, department_id=sales)
    assert only_sales["months"][2]["net"] == 1000 and only_sales["headcount"] == 1
    recent = admin.get("/reports")["months"]
    assert (recent[-1]["year"], recent[-1]["month"]) == (date.today().year, date.today().month)
    future = admin.get("/reports", year=NEXT)["months"]
    assert all(x["headcount"] is None for x in future)


def test_insights_only_show_own_team(admin, hire):
    boss = hire("boss")
    bob, eve = hire("bob", boss), hire("eve")
    day = date.today() - timedelta(1)
    while day.weekday() > 4:
        day -= timedelta(1)
    entry = {"employee_id": bob.id, "date": str(day), "clock_in": "10:00", "clock_out": "18:00"}
    admin.post("/attendance", entry)
    admin.post("/attendance", entry | {"employee_id": eve.id, "clock_in": "08:30"})
    row = boss.get("/insights/team")["attendance"][-1]
    assert row == {"date": str(day), "on_time": 0, "late": 1, "on_leave": 0, "not_in": 0}
    assert eve.get("/insights/team")["attendance"][-1]["on_time"] == 0
    assert sum(w["hours"] for w in bob.get("/insights/me")["hours"]) == 8
    assert admin.get("/insights/me")["hours"][-1]["hours"] == 0
