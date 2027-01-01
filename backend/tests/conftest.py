import os
import tempfile

_dir = tempfile.mkdtemp()
# Set TEST_DATABASE_URL to run the same tests against PostgreSQL. Its tables are wiped.
# "{worker}" in the URL becomes gw0, gw1... so parallel workers get a database each.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_dir}/test.db").replace(
    "{worker}", os.environ.get("PYTEST_XDIST_WORKER", "gw0")
)
os.environ["UPLOAD_DIR"] = f"{_dir}/uploads"
os.environ["SECRET_KEY"] = "test-key-that-is-long-enough-for-hs256"

import bcrypt  # noqa: E402

# Cheap hashing: the tests create many accounts
_gensalt = bcrypt.gensalt
bcrypt.gensalt = lambda: _gensalt(4)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

PASSWORD = "a-strong-password"


class Api:
    """A signed-in browser session."""

    def __init__(self):
        self.http = TestClient(app)
        self.id = None

    def call(self, method, path, expect=None, **kw):
        r = self.http.request(method, f"/api{path}", **kw)
        if expect is None:
            assert r.status_code < 300, f"{method} {path}: {r.status_code} {r.text}"
        else:
            assert r.status_code == expect, f"{method} {path}: {r.status_code} {r.text}"
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r

    def get(self, path, expect=None, **params):
        return self.call("GET", path, expect, params=params)

    def post(self, path, body=None, expect=None):
        return self.call("POST", path, expect, json=body)

    def put(self, path, body, expect=None):
        return self.call("PUT", path, expect, json=body)

    def patch(self, path, body, expect=None):
        return self.call("PATCH", path, expect, json=body)

    def delete(self, path, expect=None):
        return self.call("DELETE", path, expect)

    def upload(self, name="file.pdf", content=b"data", expect=None):
        return self.call("POST", "/files", expect, files={"file": (name, content)})


@pytest.fixture
def admin():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    api = Api()
    api.id = api.post("/auth/setup", {
        "company_name": "Test Co", "currency": "USD", "timezone": "UTC",
        "first_name": "Ada", "last_name": "Admin", "email": "ada@example.com", "password": PASSWORD,
    })["id"]
    return api


@pytest.fixture
def hire(admin):
    def _hire(first, manager=None, hire_date="2020-01-01", salary=None, sign_in=True):
        made = admin.post("/employees", {
            "first_name": first, "last_name": "Test", "work_email": f"{first}@example.com",
            "job_title": "Engineer", "hire_date": hire_date, "manager_id": manager and manager.id,
            "monthly_salary": salary,
        })
        api = Api()
        api.id = made["id"]
        if sign_in:
            api.post("/auth/login", {"email": made["work_email"], "password": made["temporary_password"]})
            api.post("/auth/password", {"current_password": made["temporary_password"], "new_password": PASSWORD})
        return api

    return _hire
