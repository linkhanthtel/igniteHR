# igniteHR

HR software built with React, Tailwind CSS, FastAPI and SQLite (ready for PostgreSQL).

## Start

Needs Python 3.11+ and Node 22+.

```sh
./dev.sh --demo   # with a demo company
./dev.sh          # empty: the first visit asks you to set up your company
```

Open http://localhost:5173. API documentation is at http://localhost:8000/api/docs.

Demo accounts, all with the password `demo-password`:

| Role | Email |
| --- | --- |
| HR admin | maya.lindqvist@example.com |
| Manager | priya.raman@example.com |
| Employee | aisha.bello@example.com |
| Demo User | demo.user@example.com |

To start again, stop the app and delete `backend/ignitehr.db*` and `backend/uploads`.

## Who can do what

- **Employee**: own profile, attendance, leave, payslips, expenses, goals and reviews.
- **Manager**: anyone with people reporting to them. Approves leave and expenses, corrects attendance
  and writes reviews for their whole reporting line. Managers do not see salaries.
- **HR admin**: everything. Nobody can approve their own request, unless they are the only HR admin.

## Structure

```
backend/app/models.py      database tables
backend/app/services.py    business rules: working days, leave balances, payroll
backend/app/deps.py        sign-in and permissions
backend/app/routers/       API endpoints by area
backend/migrations/        database migrations
frontend/src/ui.jsx        shared components (buttons, tables, forms, dialogs)
frontend/src/charts.jsx    shared chart card (Recharts), with summary and table view
frontend/src/pages/        pages by area
frontend/src/index.css     colours and font
```

## Tests

```sh
cd backend && .venv/bin/python -m pytest -n 4
```

## Change the database structure

Edit `models.py`, then:

```sh
cd backend
.venv/bin/alembic revision --autogenerate -m "what changed"
.venv/bin/alembic upgrade head
```

## Move to PostgreSQL

1. Create a database and set `DATABASE_URL` in `backend/.env` (see `.env.example`).
2. Run `.venv/bin/alembic upgrade head` in `backend`.

This creates an empty database. Existing SQLite data has to be copied separately, for example with
`pgloader` (data only), followed by resetting the id sequences.

To run the tests on PostgreSQL, create databases `gw0` to `gw3` and set
`TEST_DATABASE_URL="postgresql+psycopg://user@localhost/{worker}"`. The tests wipe these databases.

## Production

```sh
cd frontend && npm ci && npm run build
cd ../backend && .venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

FastAPI then serves the built frontend as well. Put it behind a reverse proxy with HTTPS, set
`SECRET_KEY` and `COOKIE_SECURE=true`, and back up both the database and the uploads folder.
