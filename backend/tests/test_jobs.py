"""Background jobs (increment 3.0, ADR-016): run records, idempotency, retries, alerts,
watchdog, the operations endpoint, and the scheduled import purge run by a real worker."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app import mail
from app.config import get_settings
from app.jobs import schedule
from app.jobs.schedule import PURGE_IMPORTS, SCHEDULED, WATCHDOG, job_health, watchdog
from app.jobs.tracking import MAX_ATTEMPTS, run_tracked
from tests.helpers import create_org, new_client, signed_in
from tests.test_import_commit import commit, prepared


@pytest.fixture
def owner():
    c = signed_in("vorstand@club.de", "Vera Vorstand")
    create_org(c)
    c.post("/org/membership-categories", json={"name": "Erwachsene"})
    c.post("/org/departments", json={"name": "Fußball"})
    return c


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ops_alert_email", "ops@example.test")
    monkeypatch.setattr(s, "ops_token", "ops-secret")
    return s


def run_row(owner_engine, job: str, key: str):
    with owner_engine.connect() as c:
        return c.execute(
            text("SELECT * FROM job_runs WHERE job = :j AND run_key = :k"), {"j": job, "k": key}
        ).one_or_none()


def alerts(owner_engine) -> list:
    with owner_engine.connect() as c:
        return c.execute(text("SELECT kind, job, run_key, message FROM ops_alerts")).all()


class Counter:
    def __init__(self, fail_times: int = 0, exc: Exception | None = None):
        self.calls = 0
        self.fail_times = fail_times
        self.exc = exc or RuntimeError("boom")

    def __call__(self) -> int:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.exc
        return 7


# --- Run records ------------------------------------------------------------------------


def test_a_run_key_runs_once(owner_engine):
    fn = Counter()
    assert run_tracked("demo", "2026-12-10", fn) == 7
    assert run_tracked("demo", "2026-12-10", fn) is None  # second trigger the same day
    assert fn.calls == 1
    row = run_row(owner_engine, "demo", "2026-12-10")
    assert (row.status, row.attempts, row.affected_count) == ("succeeded", 1, 7)
    assert row.finished_at is not None and row.error_code is None
    assert run_tracked("demo", "2026-12-11", fn) == 7  # the next day runs again
    assert fn.calls == 2


def test_failure_is_recorded_and_the_retry_succeeds(owner_engine):
    fn = Counter(fail_times=1)
    with pytest.raises(RuntimeError):
        run_tracked("demo", "k", fn)
    row = run_row(owner_engine, "demo", "k")
    assert (row.status, row.attempts, row.error_code) == ("failed", 1, "RuntimeError")
    assert run_tracked("demo", "k", fn) == 7
    row = run_row(owner_engine, "demo", "k")
    assert (row.status, row.attempts, row.error_code) == ("succeeded", 2, None)
    assert alerts(owner_engine) == []


def test_dead_after_max_attempts_alerts_once(owner_engine, settings):
    fn = Counter(fail_times=99)
    for _ in range(MAX_ATTEMPTS):
        with pytest.raises(RuntimeError):
            run_tracked("demo", "k", fn)
    row = run_row(owner_engine, "demo", "k")
    assert (row.status, row.attempts) == ("dead", MAX_ATTEMPTS)
    assert run_tracked("demo", "k", fn) is None  # a dead run is not started again
    assert fn.calls == MAX_ATTEMPTS
    [alert] = alerts(owner_engine)
    assert (alert.kind, alert.job, alert.run_key) == ("job_dead", "demo", "k")
    sent = [m for m in mail.OUTBOX if m.to == "ops@example.test"]
    assert len(sent) == 1 and "job_dead" in sent[0].subject


def test_error_details_never_store_the_exception_message(owner_engine, settings):
    fn = Counter(fail_times=99, exc=ValueError("Anna Schmidt, 1990-01-01"))
    for _ in range(MAX_ATTEMPTS):
        with pytest.raises(ValueError):
            run_tracked("demo", "k", fn)
    assert run_row(owner_engine, "demo", "k").error_code == "ValueError"
    [alert] = alerts(owner_engine)
    assert "Anna" not in alert.message and "ValueError" in alert.message


def test_a_crashed_run_is_taken_over_but_a_live_one_is_not(owner_engine):
    with owner_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO job_runs (job, run_key, status, started_at) VALUES "
                "('demo', 'crashed', 'running', now() - interval '2 hours'), "
                "('demo', 'live', 'running', now() - interval '5 minutes')"
            )
        )
    fn = Counter()
    assert run_tracked("demo", "live", fn) is None
    assert run_tracked("demo", "crashed", fn) == 7
    assert run_row(owner_engine, "demo", "crashed").attempts == 2


def test_the_api_role_cannot_delete_job_history(app_engine):
    run_tracked("demo", "k", Counter())
    with pytest.raises(Exception, match="permission denied"), app_engine.begin() as c:
        c.execute(text("DELETE FROM job_runs"))


# --- Schedule and worker ----------------------------------------------------------------


def test_every_scheduled_job_is_registered_with_retries():
    from app.jobs.worker import RETRY, app

    registered = {p.periodic_id: p for p in app.periodic_registry.periodic_tasks.values()}
    assert set(registered) == {job.name for job in SCHEDULED}
    for job in SCHEDULED:
        periodic = registered[job.name]
        assert periodic.cron == job.cron
        assert str(periodic.tzinfo) == "Europe/Berlin"
        assert periodic.task.retry_strategy == RETRY
        assert periodic.task.queueing_lock == job.name
    assert RETRY.max_attempts == MAX_ATTEMPTS
    assert PURGE_IMPORTS.cron == "30 3 * * *"  # daily, 03:30 German time


def test_run_key_is_the_local_day():
    from app.jobs.worker import run_key_for

    late_evening_utc = int(datetime(2026, 12, 10, 23, 30, tzinfo=UTC).timestamp())
    assert run_key_for(late_evening_utc, "%Y-%m-%d") == "2026-12-11"


def _expired_and_fresh_import(owner, owner_engine) -> tuple[dict, dict]:
    old = prepared(owner, "1;Anna;Schmidt;;;;;;")
    commit(owner, old)
    fresh = prepared(owner, "2;Ben;Becker;;;;;;")
    with owner_engine.begin() as c:
        c.execute(
            text("UPDATE import_jobs SET purge_after = now() - interval '1 day' WHERE id = :a"),
            {"a": old["id"]},
        )
    return old, fresh


def test_the_worker_runs_the_scheduled_purge_once_per_day(owner, owner_engine):
    from app.jobs.worker import QUEUE, app, purge_expired_imports_task

    old, fresh = _expired_and_fresh_import(owner, owner_engine)
    ts = int(datetime(2026, 12, 10, 3, 30, tzinfo=UTC).timestamp())
    with app.open():
        purge_expired_imports_task.defer(timestamp=ts)
    app.run_worker(queues=[QUEUE], wait=False)

    row = run_row(owner_engine, PURGE_IMPORTS.name, "2026-12-10")
    assert (row.status, row.affected_count) == ("succeeded", 1)
    assert owner.get(f"/org/imports/{old['id']}").json()["purged"] is True
    assert owner.get(f"/org/imports/{fresh['id']}").json()["purged"] is False

    # Triggered again the same day (a second worker, a manual run): nothing happens.
    with app.open():
        purge_expired_imports_task.defer(timestamp=ts)
    app.run_worker(queues=[QUEUE], wait=False)
    row = run_row(owner_engine, PURGE_IMPORTS.name, "2026-12-10")
    assert (row.attempts, row.affected_count) == (1, 1)
    with owner_engine.connect() as c:
        # Only the purge jobs: within 10 minutes after a real :05 tick the worker also
        # catches up on that hour's watchdog, which must not make this test flaky.
        statuses = c.scalars(
            text("SELECT status::text FROM procrastinate_jobs WHERE task_name = :t"),
            {"t": PURGE_IMPORTS.name},
        ).all()
    assert statuses == ["succeeded", "succeeded"]


def test_a_failing_purge_is_retried_by_the_queue(owner_engine, monkeypatch):
    from app.jobs import worker
    from app.jobs.worker import QUEUE, app, purge_expired_imports_task

    calls = Counter(fail_times=1)
    monkeypatch.setattr(worker, "purge_expired_imports", calls)
    ts = int(datetime(2026, 12, 12, 3, 30, tzinfo=UTC).timestamp())
    with app.open():
        purge_expired_imports_task.defer(timestamp=ts)
    app.run_worker(queues=[QUEUE], wait=False)
    with owner_engine.begin() as c:
        job = c.execute(
            text("SELECT status::text, attempts FROM procrastinate_jobs WHERE task_name = :t"),
            {"t": PURGE_IMPORTS.name},
        ).one()
        assert job.status == "todo" and job.attempts == 1  # scheduled for a retry
        c.execute(text("UPDATE procrastinate_jobs SET scheduled_at = now()"))  # skip the wait
    app.run_worker(queues=[QUEUE], wait=False)
    row = run_row(owner_engine, PURGE_IMPORTS.name, "2026-12-12")
    assert (row.status, row.attempts) == ("succeeded", 2)


def test_manual_maintenance_run_shares_todays_run_record(owner, owner_engine):
    from app import maintenance

    _expired_and_fresh_import(owner, owner_engine)
    maintenance.main()
    maintenance.main()
    with owner_engine.connect() as c:
        rows = c.execute(text("SELECT attempts, affected_count FROM job_runs")).all()
    assert [(r.attempts, r.affected_count) for r in rows] == [(1, 1)]


# --- Watchdog and health ----------------------------------------------------------------


def _succeeded(owner_engine, job: str, at: datetime) -> None:
    with owner_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO job_runs (job, run_key, status, started_at, finished_at) "
                "VALUES (:j, :k, 'succeeded', :t, :t)"
            ),
            {"j": job, "k": at.isoformat(), "t": at},
        )


def test_without_any_run_the_scheduler_counts_as_not_started():
    assert all(h.overdue for h in job_health())


def test_a_fresh_deployment_is_not_overdue_in_its_first_hours(owner_engine, settings):
    now = datetime.now(UTC)
    _succeeded(owner_engine, WATCHDOG.name, now - timedelta(hours=1))
    health = {h.name: h for h in job_health(now)}
    assert health[PURGE_IMPORTS.name].overdue is False
    assert health[PURGE_IMPORTS.name].last_success_at is None
    assert watchdog(now) == 0


def test_watchdog_alerts_once_per_day_when_the_purge_is_overdue(owner_engine, settings):
    now = datetime.now(UTC)
    _succeeded(owner_engine, PURGE_IMPORTS.name, now - timedelta(hours=30))
    _succeeded(owner_engine, WATCHDOG.name, now - timedelta(minutes=30))
    assert watchdog(now) == 1
    assert watchdog(now + timedelta(hours=1)) == 0  # same day: no second alert
    [alert] = alerts(owner_engine)
    assert (alert.kind, alert.job) == ("job_stale", PURGE_IMPORTS.name)
    assert len([m for m in mail.OUTBOX if m.to == "ops@example.test"]) == 1
    _succeeded(owner_engine, PURGE_IMPORTS.name, now)
    assert watchdog(now + timedelta(hours=2)) == 0


def test_watchdog_does_not_alert_on_a_job_inside_its_interval(owner_engine, settings):
    now = datetime.now(UTC)
    _succeeded(owner_engine, PURGE_IMPORTS.name, now - timedelta(hours=20))
    _succeeded(owner_engine, WATCHDOG.name, now)
    assert watchdog(now) == 0
    assert alerts(owner_engine) == []


# --- Operations endpoint ----------------------------------------------------------------


def test_ops_endpoint_is_hidden_without_a_configured_token(monkeypatch):
    monkeypatch.setattr(get_settings(), "ops_token", "")
    assert new_client().get("/ops/jobs", headers={"X-Ops-Token": ""}).status_code == 404


def test_ops_endpoint_needs_the_token(settings):
    c = new_client()
    assert c.get("/ops/jobs").status_code == 401
    assert c.get("/ops/jobs", headers={"X-Ops-Token": "wrong"}).status_code == 401


def test_ops_endpoint_reports_healthy_and_overdue(owner_engine, settings):
    c = new_client()
    headers = {"X-Ops-Token": "ops-secret"}
    r = c.get("/ops/jobs", headers=headers)
    assert r.status_code == 503 and r.json()["healthy"] is False  # never started

    now = datetime.now(UTC)
    for job in SCHEDULED:
        _succeeded(owner_engine, job.name, now - timedelta(minutes=10))
    r = c.get("/ops/jobs", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["healthy"] is True
    assert {j["name"] for j in body["jobs"]} == {"purge_expired_imports", "watchdog"}

    with owner_engine.begin() as c2:
        c2.execute(text("UPDATE job_runs SET finished_at = now() - interval '30 hours'"))
    r = c.get("/ops/jobs", headers=headers)
    assert r.status_code == 503
    overdue = {j["name"] for j in r.json()["jobs"] if j["overdue"]}
    assert PURGE_IMPORTS.name in overdue


def test_ops_endpoint_is_unhealthy_after_a_dead_run(owner_engine, settings):
    now = datetime.now(UTC)
    for job in SCHEDULED:
        _succeeded(owner_engine, job.name, now - timedelta(minutes=10))
    for _ in range(MAX_ATTEMPTS):
        with pytest.raises(RuntimeError):
            run_tracked(PURGE_IMPORTS.name, "today", Counter(fail_times=99))
    r = new_client().get("/ops/jobs", headers={"X-Ops-Token": "ops-secret"})
    assert r.status_code == 503
    assert r.json()["recent_alerts"][0]["kind"] == "job_dead"


def test_schedule_module_lists_only_known_jobs():
    assert [j.name for j in schedule.SCHEDULED] == ["purge_expired_imports", "watchdog"]
