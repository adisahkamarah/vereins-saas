"""Operations endpoint for monitoring background jobs.

GET /ops/jobs answers 200 when every scheduled job has succeeded within its allowed
interval and 503 otherwise, so an external uptime monitor can alert even when the worker
itself is down (the in-process watchdog cannot notice that). It needs the shared secret
from APP_OPS_TOKEN in the X-Ops-Token header; without a configured token the endpoint
does not exist (404). It returns job names, times and statuses only, no tenant data.
"""

import hmac
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from app.config import get_settings
from app.db import get_engine
from app.jobs.schedule import job_health

router = APIRouter(prefix="/ops", tags=["ops"])


class JobStatusOut(BaseModel):
    name: str
    last_success_at: datetime | None
    last_status: str | None
    overdue: bool


class AlertOut(BaseModel):
    kind: str
    job: str
    run_key: str
    created_at: datetime


class OpsJobsOut(BaseModel):
    healthy: bool
    jobs: list[JobStatusOut]
    recent_alerts: list[AlertOut]


@router.get("/jobs", response_model=OpsJobsOut)
def jobs_status(
    response: Response, x_ops_token: Annotated[str | None, Header()] = None
) -> OpsJobsOut:
    expected = get_settings().ops_token
    if not expected:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not Found")
    if not x_ops_token or not hmac.compare_digest(x_ops_token, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="invalid_ops_token")
    jobs = [JobStatusOut(**h.__dict__) for h in job_health()]
    with get_engine().connect() as c:
        alerts = [
            AlertOut(kind=r.kind, job=r.job, run_key=r.run_key, created_at=r.created_at)
            for r in c.execute(
                text(
                    "SELECT kind, job, run_key, created_at FROM ops_alerts "
                    "WHERE created_at > now() - interval '7 days' ORDER BY created_at DESC"
                )
            )
        ]
    healthy = not any(j.overdue or j.last_status == "dead" for j in jobs)
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return OpsJobsOut(healthy=healthy, jobs=jobs, recent_alerts=alerts)
