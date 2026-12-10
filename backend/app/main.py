"""FastAPI application entry point."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.routers import (
    audit_log,
    auth,
    departments,
    imports,
    invitations,
    members,
    ops,
    orgs,
    roles,
)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = "x-requested-with"

app = FastAPI(title="Vereins-SaaS API", version="0.1.0")


@app.middleware("http")
async def csrf_guard(request: Request, call_next):
    """Cookie-authenticated writes must carry a custom header.

    Browsers cannot send custom headers cross-site without a CORS preflight, which this
    API does not allow, so a forged form post from another site is rejected.
    """
    if request.method in UNSAFE_METHODS and not request.headers.get(CSRF_HEADER):
        return JSONResponse({"detail": "csrf_header_missing"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    # API responses contain personal data: never store them in browser or proxy caches.
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health", tags=["meta"])
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(orgs.router)
app.include_router(roles.router)
app.include_router(invitations.router)
app.include_router(departments.router)
app.include_router(audit_log.router)
app.include_router(members.router)
app.include_router(imports.router)
app.include_router(ops.router)
