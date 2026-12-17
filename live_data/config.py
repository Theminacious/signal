"""Server-side Meta configuration shared by CLI and the private workspace."""

import os
from pathlib import Path

from dotenv import load_dotenv

from live_data.hosted import hosted_meta_access, is_hosted, meta_token_for_access
from live_data.meta import MetaBusinessDiscovery
from live_data.workspace import pilot_enabled, workspace_store


def configured_provider(*, batch=False):
    if is_hosted():
        from live_data.cloud_store import CloudStore

        config, access = hosted_meta_access()
        store = CloudStore(config, access)
        return MetaBusinessDiscovery(
            meta_token_for_access(config, access), config["meta_ig_user_id"],
            config.get("meta_api_version", "v27.0"), app_secret=config.get("meta_app_secret", ""),
            batch=batch, request_guard=store.reserve_request, health_hook=store.record_health,
        )
    if os.getenv("SIGNAL_PUBLIC_DEMO", "").lower() in {"1", "true", "yes", "on"}:
        raise ValueError("Live collection is disabled in Demo Mode.")
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    guard = workspace_store().reserve_request if pilot_enabled() else None
    return MetaBusinessDiscovery(
        os.getenv("SIGNAL_META_ACCESS_TOKEN", ""),
        os.getenv("SIGNAL_META_IG_USER_ID", ""),
        os.getenv("SIGNAL_META_API_VERSION", "v27.0"),
        app_secret=os.getenv("SIGNAL_META_APP_SECRET", ""),
        batch=batch, request_guard=guard,
    )
