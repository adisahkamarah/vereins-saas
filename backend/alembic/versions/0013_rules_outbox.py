"""HR groundwork part 2: rule values and the outbox (Phase 3, increment 3.2).

- rule_values: legal and configurable values (statutory minimums, retention periods,
  holiday data sources) as dated data with a source and a verification status. Platform
  table without org_id. The API role can only read it; values are added and verified with
  owner credentials (python -m app.rules). Periods of one domain/key never overlap. A value
  is never edited: it is ended (valid_to) and a new row is added, which starts unverified.
- outbox_events: one event per change of member (and later HR and file) data, written in
  the same transaction as the change. Ids and names only, never personal values. The API
  role may only insert, so it can neither read nor rewrite the event stream. Consumers
  (notifications, webhooks, payroll change detection) come with later increments.

Revision ID: 0013
"""

import os

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")


def upgrade() -> None:
    op.execute(
        f"""
        -- Trusted extension (PostgreSQL 13+): the database owner may create it.
        CREATE EXTENSION IF NOT EXISTS btree_gist;

        CREATE TABLE rule_values (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            domain text NOT NULL CHECK (domain ~ '^[a-z][a-z0-9_]*$'),
            key text NOT NULL CHECK (key ~ '^[a-z][a-z0-9_.]*$'),
            value jsonb NOT NULL,
            valid_from date NOT NULL,
            valid_to date CHECK (valid_to IS NULL OR valid_to > valid_from),
            source_url text NOT NULL CHECK (source_url ~ '^https://'),
            note text,
            status text NOT NULL DEFAULT 'unverified'
                CHECK (status IN ('unverified', 'verified')),
            verified_by text,
            verified_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            CHECK ((status = 'verified') = (verified_by IS NOT NULL AND verified_at IS NOT NULL)),
            EXCLUDE USING gist (
                domain WITH =, key WITH =, daterange(valid_from, valid_to, '[)') WITH &&
            )
        );

        -- Only the end date and the verification may change; a new value is a new row.
        CREATE FUNCTION rule_values_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.domain IS DISTINCT FROM OLD.domain OR NEW.key IS DISTINCT FROM OLD.key
               OR NEW.value IS DISTINCT FROM OLD.value
               OR NEW.valid_from IS DISTINCT FROM OLD.valid_from
               OR NEW.source_url IS DISTINCT FROM OLD.source_url THEN
                RAISE EXCEPTION 'rule_values_immutable' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER rule_values_guard BEFORE UPDATE ON rule_values
            FOR EACH ROW EXECUTE FUNCTION rule_values_guard();

        GRANT SELECT ON rule_values TO {APP_ROLE};

        CREATE TABLE outbox_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            org_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            type text NOT NULL CHECK (type ~ '^[a-z_]+\\.[a-z_]+$'),
            entity text NOT NULL,
            entity_id text,
            payload jsonb NOT NULL DEFAULT '{{}}'::jsonb,
            occurred_at timestamptz NOT NULL DEFAULT now(),
            processed_at timestamptz
        );
        CREATE INDEX outbox_events_pending_idx ON outbox_events (id) WHERE processed_at IS NULL;
        ALTER TABLE outbox_events ENABLE ROW LEVEL SECURITY;
        CREATE POLICY outbox_insert ON outbox_events FOR INSERT
            WITH CHECK (org_id = app_current_org());
        GRANT INSERT ON outbox_events TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS outbox_events;
        DROP TABLE IF EXISTS rule_values;
        DROP FUNCTION IF EXISTS rule_values_guard();
        """
    )
