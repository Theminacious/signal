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


def meta_configuration_status(config):
    token = config.get("meta_system_user_token")
    instagram_id = config.get("meta_ig_user_id")
    profile_url = config.get("health_profile_url")
    parsed_url = urlparse(profile_url) if isinstance(profile_url, str) else None
    version = config.get("meta_api_version", "v27.0")
    return {
        "System User token configured": (
            isinstance(token, str) and bool(token.strip()) and not token.strip().startswith("<")
        ),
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
    if (config.get("meta_approved") is not True
            or config.get("security_verified") is not True
            or not all(meta_configuration_status(config).values())):
        raise PermissionError("Hosted Meta access is disabled until its release checks are complete.")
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
