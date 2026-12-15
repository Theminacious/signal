"""Server-side password authentication for the hosted stakeholder workspace."""

import argparse
import hashlib
import hmac
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from getpass import getpass
from time import time

from live_data import ProviderError
from live_data.hosted import HostedAccess

_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,63}\Z")
_SCRYPT_N = 1 << 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_MAXMEM = 64 * 1024 * 1024
_SALT_BYTES = 16
_HASH_BYTES = 32
_MIN_PASSWORD_LENGTH = 12
_MAX_PASSWORD_LENGTH = 1024
_MIN_TTL = 60
_MAX_TTL = 12 * 60 * 60


@dataclass(frozen=True)
class HostedSession:
    username: str
    owner: str
    password_fingerprint: str
    revision: str
    issued_at: float


def normalize_username(username):
    if not isinstance(username, str):
        return None
    normalized = username.strip().lower()
    return normalized if _USERNAME.fullmatch(normalized) else None


def password_hash(password):
    if not isinstance(password, str) or not _MIN_PASSWORD_LENGTH <= len(password) <= _MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must be between {_MIN_PASSWORD_LENGTH} and {_MAX_PASSWORD_LENGTH} characters.")
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM, dklen=_HASH_BYTES,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password, encoded):
    if (not isinstance(password, str) or not _MIN_PASSWORD_LENGTH <= len(password) <= _MAX_PASSWORD_LENGTH
            or not isinstance(encoded, str)):
        return False
    try:
        algorithm, n, r, p, salt_hex, digest_hex = encoded.split("$")
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        if (algorithm != "scrypt" or (int(n), int(r), int(p)) != (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
                or len(salt) != _SALT_BYTES or len(expected) != _HASH_BYTES):
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
            maxmem=_SCRYPT_MAXMEM, dklen=_HASH_BYTES,
        )
    except (ValueError, TypeError, UnicodeError):
        return False
    return hmac.compare_digest(actual, expected)


def _accounts(auth_config):
    accounts = auth_config.get("password_hashes")
    if not isinstance(accounts, Mapping) or not accounts:
        return {}
    valid = {}
    for username, encoded in accounts.items():
        normalized = normalize_username(username)
        if normalized != username or not _valid_hash_format(encoded):
            return {}
        valid[username] = encoded
    return valid


def _valid_hash_format(encoded):
    if not isinstance(encoded, str):
        return False
    try:
        algorithm, n, r, p, salt_hex, digest_hex = encoded.split("$")
        return (
            algorithm == "scrypt"
            and (int(n), int(r), int(p)) == (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
            and len(bytes.fromhex(salt_hex)) == _SALT_BYTES
            and len(bytes.fromhex(digest_hex)) == _HASH_BYTES
        )
    except (ValueError, TypeError):
        return False


def auth_ready(cloud_config, auth_config):
    if not isinstance(cloud_config, Mapping) or not isinstance(auth_config, Mapping):
        return False
    if auth_config.get("enabled") is not True:
        return False
    if not all(cloud_config.get(flag) is True for flag in ("enabled", "meta_approved", "security_verified")):
        return False
    required_cloud = ("database_url", "meta_system_user_token", "meta_ig_user_id", "health_profile_url")
    if not all(isinstance(cloud_config.get(key), str) and cloud_config[key] for key in required_cloud):
        return False
    max_attempts = auth_config.get("max_login_attempts", 5)
    window = auth_config.get("login_window_seconds", 900)
    ttl = auth_config.get("session_ttl_seconds", 28800)
    return bool(
        _accounts(auth_config)
        and isinstance(auth_config.get("auth_revision"), str)
        and len(auth_config["auth_revision"]) >= 16
        and isinstance(auth_config.get("rate_limit_key"), str)
        and len(auth_config["rate_limit_key"]) >= 32
        and type(max_attempts) is int and 1 <= max_attempts <= 20
        and type(window) is int and 60 <= window <= 86400
        and type(ttl) is int and _MIN_TTL <= ttl <= _MAX_TTL
    )


def _owner_id(username):
    return "stakeholder-" + hashlib.sha256(username.encode("utf-8")).hexdigest()


def _password_fingerprint(encoded):
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def authenticate_password(cloud_config, auth_config, username, password, attempt_store, *, now=None):
    if not auth_ready(cloud_config, auth_config):
        return None
    normalized = normalize_username(username)
    account = _accounts(auth_config)
    encoded = account.get(normalized) if normalized else None
    principal = normalized if encoded else "invalid-username"
    throttle_key = hmac.new(
        auth_config["rate_limit_key"].encode("utf-8"), principal.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    limit = auth_config.get("max_login_attempts", 5)
    window = auth_config.get("login_window_seconds", 900)
    if type(limit) is not int or not 1 <= limit <= 20 or type(window) is not int or not 60 <= window <= 86400:
        return None
    if not attempt_store.allow_attempt(throttle_key, limit, window):
        return None
    valid = verify_password(password, encoded) if encoded else verify_password(password, _DUMMY_HASH)
    if not (encoded and valid):
        return None
    attempt_store.clear_attempts(throttle_key)
    issued_at = time() if now is None else now
    ttl = auth_config.get("session_ttl_seconds", 28800)
    if type(ttl) is not int or not _MIN_TTL <= ttl <= _MAX_TTL:
        return None
    return HostedSession(
        username=normalized,
        owner=_owner_id(normalized),
        password_fingerprint=_password_fingerprint(encoded),
        revision=auth_config["auth_revision"],
        issued_at=issued_at,
    )


def authorized_session(cloud_config, auth_config, session, *, now=None):
    if not auth_ready(cloud_config, auth_config) or not isinstance(session, dict):
        return None
    username = normalize_username(session.get("username"))
    accounts = _accounts(auth_config)
    encoded = accounts.get(username) if username else None
    issued_at = session.get("issued_at")
    ttl = auth_config.get("session_ttl_seconds", 28800)
    current_time = time() if now is None else now
    if (not encoded or type(issued_at) not in (int, float) or not _MIN_TTL <= ttl <= _MAX_TTL
            or current_time < issued_at or current_time >= issued_at + ttl
            or session.get("revision") != auth_config["auth_revision"]
            or not hmac.compare_digest(
                str(session.get("password_fingerprint", "")), _password_fingerprint(encoded)
            )):
        return None
    return HostedAccess(_owner_id(username), issued_at + ttl)


class LoginAttemptStore:
    """Durable, serialized login throttling in the hosted PostgreSQL database."""

    def __init__(self, database_url):
        self._database_url = database_url

    def _connect(self):
        import certifi
        import psycopg

        return psycopg.connect(
            self._database_url, sslmode="verify-full", sslrootcert=certifi.where(),
            connect_timeout=5, client_encoding="UTF8",
        )

    @staticmethod
    def _principal(username):
        principal = hashlib.sha256(username.encode("utf-8")).hexdigest()
        lock_id = int.from_bytes(bytes.fromhex(principal[:16]), "big", signed=True)
        return principal, lock_id

    def allow_attempt(self, username, limit, window_seconds):
        import psycopg

        principal, lock_id = self._principal(username)
        try:
            with self._connect() as db:
                db.execute("SET LOCAL statement_timeout = '5s'")
                db.execute("SET LOCAL lock_timeout = '4s'")
                db.execute("SELECT pg_advisory_xact_lock(%s)", (lock_id,))
                db.execute(
                    "DELETE FROM signal_cloud.login_attempts "
                    "WHERE attempted_at <= clock_timestamp() - interval '1 day'"
                )
                db.execute(
                    "DELETE FROM signal_cloud.login_attempts WHERE principal = %s "
                    "AND attempted_at <= clock_timestamp() - %s * interval '1 second'",
                    (principal, window_seconds),
                )
                attempts = db.execute(
                    "SELECT count(*) FROM signal_cloud.login_attempts WHERE principal = %s", (principal,)
                ).fetchone()[0]
                if attempts >= limit:
                    return False
                db.execute("INSERT INTO signal_cloud.login_attempts (principal) VALUES (%s)", (principal,))
            return True
        except (psycopg.Error, OSError, ValueError):
            raise ProviderError("Sign-in protection is unavailable. Try again later.") from None

    def clear_attempts(self, username):
        import psycopg

        principal, lock_id = self._principal(username)
        try:
            with self._connect() as db:
                db.execute("SET LOCAL statement_timeout = '5s'")
                db.execute("SET LOCAL lock_timeout = '4s'")
                db.execute("SELECT pg_advisory_xact_lock(%s)", (lock_id,))
                db.execute("DELETE FROM signal_cloud.login_attempts WHERE principal = %s", (principal,))
        except (psycopg.Error, OSError, ValueError):
            raise ProviderError("Sign-in protection is unavailable. Try again later.") from None


def _hash_password_cli():
    first = getpass("Stakeholder password (hidden): ")
    second = getpass("Confirm password (hidden): ")
    if not hmac.compare_digest(first, second):
        raise SystemExit("Passwords did not match.")
    print(password_hash(first))


_DUMMY_HASH = "scrypt$32768$8$1$" + ("00" * _SALT_BYTES) + "$" + ("00" * _HASH_BYTES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate a scrypt password hash for Streamlit Secrets.")
    parser.add_argument("--hash-password", action="store_true")
    if parser.parse_args().hash_password:
        _hash_password_cli()
