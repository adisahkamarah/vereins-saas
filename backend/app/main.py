"""FastAPI application entry point."""

import json
import logging
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app import crypto, ratelimit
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
    rules,
)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = "x-requested-with"
# Browsers send CSP violation reports without custom headers. The endpoint only logs.
CSRF_EXEMPT = {"/csp-report"}

# The API only ever returns data (JSON, CSV downloads), never pages: nothing may run or load.
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# FastAPI's interactive docs load their own scripts and are left out of the strict policy.
DOCS_PATHS = ("/docs", "/redoc")

log = logging.getLogger("vereins.csp")

# Refuse to start with a broken data key configuration (APP_DATA_KEYS, APP_DATA_KEY_CURRENT).
crypto.current_key_version()

app = FastAPI(title="Vereins-SaaS API", version="0.1.0")


@app.middleware("http")
async def csrf_guard(request: Request, call_next):
    """Cookie-authenticated writes must carry a custom header.

    Browsers cannot send custom headers cross-site without a CORS preflight, which this
    API does not allow, so a forged form post from another site is rejected.
    """
    if (
        request.method in UNSAFE_METHODS
        and request.url.path not in CSRF_EXEMPT
        and not request.headers.get(CSRF_HEADER)
    ):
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
    if not request.url.path.startswith(DOCS_PATHS):
        response.headers["Content-Security-Policy"] = API_CSP
    return response


MAX_REPORT_BYTES = 16 * 1024


def _path_only(url: object) -> str:
    """Report URLs may carry tokens in query or fragment: keep scheme, host and path only."""
    if not isinstance(url, str) or not url:
        return ""
    if "://" not in url:
        return url[:40]  # keywords such as "inline" or "eval"
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"[:200]


@app.post("/csp-report", status_code=204, tags=["meta"])
async def csp_report(request: Request) -> Response:
    """Content-Security-Policy violation reports from the web app, written to the log."""
    try:
        ratelimit.check_and_hit("csp_ip", ratelimit.client_ip(request))
    except HTTPException:
        return Response(status_code=204)  # flood: drop silently
    body = await request.body()
    if len(body) > MAX_REPORT_BYTES:
        return Response(status_code=204)
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        return Response(status_code=204)
    reports = data if isinstance(data, list) else [data]
    for item in reports[:10]:
        if not isinstance(item, dict):
            continue
        r = item.get("csp-report") or item.get("body") or {}
        if not isinstance(r, dict):
            continue
        log.warning(
            "CSP violation: directive=%s blocked=%s page=%s",
            str(r.get("effective-directive") or r.get("effectiveDirective") or "")[:60],
            _path_only(r.get("blocked-uri") or r.get("blockedURL")),
            _path_only(r.get("document-uri") or r.get("documentURL")),
        )
    return Response(status_code=204)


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
app.include_router(rules.router)
