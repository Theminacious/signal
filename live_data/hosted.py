"""Per-render authorization context for the single hosted entrypoint."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import time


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
