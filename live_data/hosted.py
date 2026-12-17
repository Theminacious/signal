"""Per-render authorization context for the single hosted entrypoint."""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import time
from urllib.parse import urlparse


@dataclass(frozen=True)
class HostedAccess:
    owner: str
    expires: float
    username: str = ""


_context = ContextVar("signal_hosted_context", default=None)


@contextmanager
def hosted_render(config, access=None):
    token = _context.set((config, access))
    try:
        yield
    finally:
        _context.reset(token)


def is_hosted():
    return _context.get() is not None


def hosted_access():
    context = _context.get()
    if context is None:
        raise PermissionError("Hosted session required.")
    config, access = context
    if access is None or time() >= access.expires:
        raise PermissionError("An invited live session is required.")
    return config, access


def hosted_database_access():
    config, access = hosted_access()
    database_url = config.get("database_url")
    if (config.get("enabled") is not True or not isinstance(database_url, str)
            or not database_url.startswith(("postgresql://", "postgres://"))):
        raise PermissionError("Hosted PostgreSQL access is not enabled.")
    return config, access


def _developer_test_allowed(config, access):
    users = config.get("developer_test_users")
    return (
        config.get("developer_test_mode") is True
        and config.get("meta_approved") is False
        and config.get("security_verified") is False
        and isinstance(users, (list, tuple))
        and access is not None
        and bool(access.username)
        and access.username in users
    )


def _meta_access_mode(config, access):
    if config.get("meta_approved") is True and config.get("security_verified") is True:
        return "production"
    if _developer_test_allowed(config, access):
        return "developer_test"
    return None


def meta_token_for_access(config, access):
    mode = _meta_access_mode(config, access)
    if mode == "production":
        token = config.get("meta_system_user_token")
    elif mode == "developer_test":
        token = config.get("meta_developer_user_access_token")
    else:
        return ""
    return token if isinstance(token, str) else ""


def _token_well_formed(token):
    return isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token) is not None


def meta_configuration_status(config, access=None):
    mode = _meta_access_mode(config, access)
    if mode is not None:
        token = meta_token_for_access(config, access)
        token_label = (
            "Production Meta token field populated" if mode == "production"
            else "Developer Facebook User token field populated"
        )
    else:
        tokens = (config.get("meta_developer_user_access_token"), config.get("meta_system_user_token"))
        token = next((candidate for candidate in tokens if _token_well_formed(candidate)), "")
        token_label = "Meta token field populated"
    instagram_id = config.get("meta_ig_user_id")
    profile_url = config.get("health_profile_url")
    parsed_url = urlparse(profile_url) if isinstance(profile_url, str) else None
    version = config.get("meta_api_version", "v27.0")
    return {
        token_label: _token_well_formed(token),
        "Instagram calling account ID configured": (
            isinstance(instagram_id, str) and instagram_id.isdigit()
        ),
        "Health profile URL configured": (
            parsed_url is not None
            and parsed_url.scheme == "https"
            and parsed_url.hostname in {"instagram.com", "www.instagram.com"}
            and bool(parsed_url.path.strip("/"))
            and "/" not in parsed_url.path.strip("/")
        ),
        "Graph API version configured": (
            isinstance(version, str) and re.fullmatch(r"v\d+\.\d+", version) is not None
        ),
    }


def hosted_meta_access():
    config, access = hosted_database_access()
    if _meta_access_mode(config, access) is None:
        if (config.get("developer_test_mode") is True
                and config.get("meta_approved") is False
                and config.get("security_verified") is False):
            raise PermissionError("Hosted Meta developer testing is disabled for this account.")
        raise PermissionError("Hosted Meta access is disabled until its release checks are complete.")
    if not all(meta_configuration_status(config, access).values()):
        raise PermissionError("Hosted Meta credentials are missing or malformed.")
    return config, access


def hosted_database_enabled():
    try:
        hosted_database_access()
    except PermissionError:
        return False
    return True


def hosted_meta_enabled():
    try:
        hosted_meta_access()
    except PermissionError:
        return False
    return True
