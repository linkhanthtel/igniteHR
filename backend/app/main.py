from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from .routers import (
    attendance, auth, employees, expenses, files, leave, organization, payroll, performance,
    recruitment, reports, tasks,
)

app = FastAPI(title="igniteHR", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

api = APIRouter(prefix="/api")
for module in (
    auth, employees, organization, attendance, leave, payroll, expenses, files, tasks, recruitment,
    performance, reports,
):
    api.include_router(module.router)


@api.get("/health", tags=["System"])
def health():
    return {"status": "ok"}


app.include_router(api)


@app.exception_handler(IntegrityError)
def conflict(request: Request, exc: IntegrityError):
    """Two people saving the same thing at once ends here, not in a server error."""
    return JSONResponse({"detail": "This conflicts with existing data. Refresh and try again"}, 409)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


# In production the built frontend is served from here too, so one process runs everything.
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        return FileResponse(DIST / "index.html")
