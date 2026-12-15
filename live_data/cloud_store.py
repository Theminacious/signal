"""PostgreSQL storage for the hosted workspace. Never falls back to local disk."""

import hashlib
import json
from contextlib import contextmanager
from dataclasses import asdict
from time import time

import certifi

from live_data import ProviderError
from live_data.hosted import hosted_access
from live_data.workspace import FEEDBACK_TOPICS, Preferences

# One installation-wide budget across stakeholders, workers and token rotations.
_LOCK = 486274010
_HOURLY_CAP = 64
_DAILY_CAP = 192


class CloudStore:
    def __init__(self, config, access):
        self._dsn = config["database_url"]
        token = config.get("meta_system_user_token", "")
        self._fingerprint = hashlib.sha256(token.encode() if isinstance(token, str) else b"").hexdigest()
        self._access = access

    @contextmanager
    def _transaction(self):
        try:
            import psycopg
        except ImportError:
            raise ProviderError("Hosted storage dependencies are unavailable.") from None

        if time() >= self._access.expires:
            raise ProviderError("The live session expired. Sign in again.")
        try:
            with psycopg.connect(self._dsn, sslmode="verify-full", sslrootcert=certifi.where(),
                                 connect_timeout=5, client_encoding="UTF8") as connection:
                connection.execute("SET LOCAL statement_timeout = '5s'")
                connection.execute("SET LOCAL lock_timeout = '4s'")
                yield connection
        except (psycopg.Error, OSError, ValueError):
            raise ProviderError("Live storage is unavailable. Try again later.") from None

    def load(self):
        with self._transaction() as db:
            row = db.execute("SELECT payload FROM signal_cloud.preferences WHERE owner = %s",
                             (self._access.owner,)).fetchone()
        if not row:
            return Preferences()
        values = row[0]
        return Preferences(**dict(values, competitors=tuple(values["competitors"]), custom=tuple(values["custom"])))

    def save(self, prefs):
        with self._transaction() as db:
            db.execute("""INSERT INTO signal_cloud.preferences VALUES (%s, %s::jsonb)
                          ON CONFLICT (owner) DO UPDATE SET payload = EXCLUDED.payload""",
                       (self._access.owner, json.dumps(asdict(prefs))))

    def save_run(self, run):
        with self._transaction() as db:
            db.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK,))
            db.execute("""INSERT INTO signal_cloud.runs VALUES (%s, %s, %s, %s::jsonb)
                          ON CONFLICT (owner, id) DO NOTHING""",
                       (self._access.owner, run.id, run.collected_at, json.dumps(run.export(), default=str)))
            db.execute("""DELETE FROM signal_cloud.runs WHERE owner = %s AND id IN (
                SELECT id FROM signal_cloud.runs WHERE owner = %s ORDER BY collected DESC, id OFFSET 30
            )""", (self._access.owner, self._access.owner))

    def read_runs(self):
        with self._transaction() as db:
            return [row[0] for row in db.execute("""SELECT payload FROM signal_cloud.runs WHERE owner = %s
                AND collected >= clock_timestamp() - interval '30 days' ORDER BY collected, id""",
                (self._access.owner,))]

    def delete_runs(self):
        with self._transaction() as db:
            db.execute("DELETE FROM signal_cloud.runs WHERE owner = %s", (self._access.owner,))

    def _event(self, kind, value=""):
        with self._transaction() as db:
            db.execute("INSERT INTO signal_cloud.events (owner, kind, value) VALUES (%s, %s, %s)",
                       (self._access.owner, kind, value))

    def feedback(self, category, rating):
        if category not in FEEDBACK_TOPICS or rating not in {"Helpful", "Needs work"}:
            raise ValueError("Choose a listed feedback option.")
        self._event("feedback", f"{category}/{rating}")

    def event(self, kind):
        if kind not in {"collection_finished", "report_exported"}:
            raise ValueError("Unknown workspace event.")
        self._event(kind)

    def reserve_request(self):
        with self._transaction() as db:
            db.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK,))
            health = db.execute("""SELECT status, retry_at > clock_timestamp()
                FROM signal_cloud.credential_health WHERE fingerprint = %s""", (self._fingerprint,)).fetchone()
            if health and health[0] == "invalid":
                raise ProviderError("Meta rejected the configured credential. Contact the workspace owner to review it.")
            if health and health[0] == "throttled" and health[1]:
                raise ProviderError("Meta rate-limit cooldown is active. Try again later.")
            hourly, daily = db.execute("""SELECT count(*) FILTER (WHERE ts > clock_timestamp() - interval '1 hour'),
                count(*) FROM signal_cloud.events WHERE kind = 'meta_request'
                AND ts > clock_timestamp() - interval '1 day'""").fetchone()
            if hourly >= _HOURLY_CAP or daily >= _DAILY_CAP:
                raise ProviderError("The hosted Instagram request allowance is exhausted. Try again later.")
            db.execute("INSERT INTO signal_cloud.events (owner, kind) VALUES (%s, 'meta_request')",
                       (self._access.owner,))
            db.execute("DELETE FROM signal_cloud.events WHERE ts < clock_timestamp() - interval '30 days'")
            db.execute("DELETE FROM signal_cloud.runs WHERE collected < clock_timestamp() - interval '30 days'")
            db.execute("DELETE FROM signal_cloud.credential_health WHERE fingerprint <> %s AND "
                       "checked < clock_timestamp() - interval '30 days'", (self._fingerprint,))

    def record_health(self, status, seconds=0):
        with self._transaction() as db:
            db.execute("""INSERT INTO signal_cloud.credential_health
                VALUES (%s, clock_timestamp(), %s, clock_timestamp() + %s * interval '1 second')
                ON CONFLICT (fingerprint) DO UPDATE SET checked = EXCLUDED.checked,
                status = EXCLUDED.status, retry_at = EXCLUDED.retry_at
                WHERE signal_cloud.credential_health.status <> 'invalid'
                AND (EXCLUDED.status = 'invalid' OR signal_cloud.credential_health.status <> 'throttled'
                     OR signal_cloud.credential_health.retry_at <= clock_timestamp()
                     OR (EXCLUDED.status = 'throttled'
                         AND EXCLUDED.retry_at > signal_cloud.credential_health.retry_at))""",
                (self._fingerprint, status, seconds))

    def health(self):
        with self._transaction() as db:
            return db.execute("""SELECT status, checked, retry_at FROM signal_cloud.credential_health
                WHERE fingerprint = %s""", (self._fingerprint,)).fetchone()


def hosted_store():
    from live_data.hosted import hosted_database_access

    return CloudStore(*hosted_database_access())
