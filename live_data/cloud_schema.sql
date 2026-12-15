-- Run as the database schema owner. The app login needs only schema usage and table DML.
CREATE SCHEMA IF NOT EXISTS signal_cloud;
REVOKE ALL ON SCHEMA signal_cloud FROM PUBLIC;

CREATE TABLE IF NOT EXISTS signal_cloud.preferences (
    owner text PRIMARY KEY,
    payload jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS signal_cloud.events (
    owner text NOT NULL,
    ts timestamptz NOT NULL DEFAULT clock_timestamp(),
    kind text NOT NULL,
    value text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS signal_events_request_window ON signal_cloud.events (kind, ts);
CREATE INDEX IF NOT EXISTS signal_events_owner ON signal_cloud.events (owner);

CREATE TABLE IF NOT EXISTS signal_cloud.runs (
    owner text NOT NULL,
    id text NOT NULL,
    collected timestamptz NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (owner, id),
    CHECK (octet_length(payload::text) <= 4194304)
);
CREATE INDEX IF NOT EXISTS signal_runs_owner_age ON signal_cloud.runs (owner, collected);

CREATE TABLE IF NOT EXISTS signal_cloud.credential_health (
    fingerprint text PRIMARY KEY,
    checked timestamptz NOT NULL,
    status text NOT NULL CHECK (status IN ('healthy', 'invalid', 'throttled', 'unavailable')),
    retry_at timestamptz
);

CREATE TABLE IF NOT EXISTS signal_cloud.login_attempts (
    principal text NOT NULL,
    attempted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS signal_login_attempts_principal_time
    ON signal_cloud.login_attempts (principal, attempted_at);
