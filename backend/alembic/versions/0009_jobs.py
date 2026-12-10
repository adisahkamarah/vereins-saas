"""Reliable background jobs (Phase 3, increment 3.0, ADR-016).

- Procrastinate's own schema (job queue, periodic defers, workers, events), taken from the
  pinned procrastinate package. Upgrading procrastinate means adding its migration files
  as a new Alembic revision; the version is pinned in pyproject.toml for that reason.
- job_runs: one row per scheduled run (job + run key, e.g. the day). The unique key makes
  a daily job run once per day however often it is triggered, and records attempts,
  outcome and affected rows for monitoring.
- ops_alerts: alerts raised for dead runs and stale jobs, one per kind, job and run key,
  so a repeated check never sends the same alert twice.

These are platform tables without org_id and without personal data. The API role may
read and write job records; it gets no DELETE on job_runs or ops_alerts, so history
cannot be erased through the application.

Revision ID: 0009
"""

import os

from procrastinate.schema import SchemaManager

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")
PROCRASTINATE_TABLES = (
    "procrastinate_jobs",
    "procrastinate_periodic_defers",
    "procrastinate_events",
    "procrastinate_workers",
)


def upgrade() -> None:
    op.execute(SchemaManager.get_schema())
    for table in PROCRASTINATE_TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {APP_ROLE}")
    op.execute(
        f"""
        GRANT USAGE, SELECT ON SEQUENCE procrastinate_jobs_id_seq,
            procrastinate_periodic_defers_id_seq, procrastinate_events_id_seq TO {APP_ROLE};

        CREATE TABLE job_runs (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            job text NOT NULL,
            run_key text NOT NULL,
            status text NOT NULL
                CHECK (status IN ('running', 'succeeded', 'failed', 'dead')),
            attempts integer NOT NULL DEFAULT 1 CHECK (attempts >= 1),
            started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            affected_count integer,
            error_code text,
            UNIQUE (job, run_key)
        );
        CREATE INDEX job_runs_job_finished_idx ON job_runs (job, finished_at DESC);
        GRANT SELECT, INSERT, UPDATE ON job_runs TO {APP_ROLE};

        CREATE TABLE ops_alerts (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN ('job_dead', 'job_stale')),
            job text NOT NULL,
            run_key text NOT NULL,
            message text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (kind, job, run_key)
        );
        GRANT SELECT, INSERT ON ops_alerts TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ops_alerts, job_runs")
    op.execute(
        """
        DROP TABLE IF EXISTS procrastinate_events, procrastinate_periodic_defers,
            procrastinate_jobs, procrastinate_workers CASCADE;
        DROP FUNCTION IF EXISTS procrastinate_defer_jobs_v2, procrastinate_defer_periodic_job_v3,
            procrastinate_fetch_job_v2, procrastinate_finish_job_v1,
            procrastinate_cancel_job_v1, procrastinate_retry_job_v1,
            procrastinate_retry_job_v2, procrastinate_notify_queue_job_inserted_v1,
            procrastinate_notify_queue_abort_job_v1,
            procrastinate_trigger_function_status_events_insert_v1,
            procrastinate_trigger_function_status_events_update_v1,
            procrastinate_trigger_function_scheduled_events_v1,
            procrastinate_trigger_abort_requested_events_procedure_v1,
            procrastinate_unlink_periodic_defers_v1, procrastinate_register_worker_v1,
            procrastinate_unregister_worker_v1, procrastinate_update_heartbeat_v1,
            procrastinate_prune_stalled_workers_v1 CASCADE;
        DROP TYPE IF EXISTS procrastinate_job_status, procrastinate_job_event_type,
            procrastinate_lock_mode, procrastinate_job_to_defer_v2 CASCADE;
        """
    )
