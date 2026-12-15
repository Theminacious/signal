"""Atomic, opt-in local history owned by the local workspace operator."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from live_data.hosted import is_hosted
from live_data.workspace import pilot_enabled, storage_root, workspace_owner


def _connect():
    directory = Path(__file__).resolve().parents[1] / "private_data"
    if pilot_enabled():
        directory = storage_root() / workspace_owner()
    elif os.getenv("SIGNAL_LOCAL_STATE_DIR"):
        directory = storage_root() / "local"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "instagram.sqlite3"
    handle = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(handle)
    database = sqlite3.connect(path)
    database.execute("PRAGMA secure_delete = ON")
    database.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, collected TEXT, payload TEXT)")
    if pilot_enabled():
        database.execute("DELETE FROM runs WHERE datetime(collected) < datetime('now', '-30 days')")
        database.commit()
    return database


def save_run(run):
    if is_hosted():
        from live_data.cloud_store import hosted_store

        return hosted_store().save_run(run)
    with closing(_connect()) as database, database:
        database.execute("INSERT OR IGNORE INTO runs VALUES (?, ?, ?)",
                         (run.id, run.collected_at, json.dumps(run.export(), default=str)))
        database.execute("DELETE FROM runs WHERE id IN "
                         "(SELECT id FROM runs ORDER BY collected DESC LIMIT -1 OFFSET 100)")


def read_runs():
    if is_hosted():
        from live_data.cloud_store import hosted_store

        return hosted_store().read_runs()
    with closing(_connect()) as database:
        rows = database.execute("SELECT payload FROM runs ORDER BY collected").fetchall()
    return [json.loads(payload) for (payload,) in rows]


def delete_runs():
    if is_hosted():
        from live_data.cloud_store import hosted_store

        return hosted_store().delete_runs()
    with closing(_connect()) as database, database:
        database.execute("DELETE FROM runs")


def restore_run(record):
    """Restore the normalized schema saved by this application, including V2.1 snapshots."""
    from datetime import date

    from live_data import Coverage, Post, Selection, Snapshot
    from live_data.market import MarketRun

    snapshots = []
    for saved in record["snapshots"]:
        row = dict(saved)
        row["posts"] = tuple(Post(**post) for post in row["posts"])
        if row.get("coverage"):
            row["coverage"] = Coverage(**row["coverage"])
        snapshots.append(Snapshot(**row))
    selection = dict(record["selection"])
    for key in ("start", "end"):
        if selection[key]:
            selection[key] = date.fromisoformat(selection[key])
    return MarketRun(
        record["id"], record["collected_at"], tuple(record["profiles"]), Selection(**selection),
        tuple(snapshots), record["failures"], record["requests"], record["seconds"],
    )


def snapshot_changes(earlier, later, strategy_before, strategy_after):
    """Report differences in observed records, with no assumptions about posts absent from a sample."""
    from datetime import datetime

    old_profiles = {item.username: item for item in earlier.snapshots}
    found = []
    for snapshot in later.snapshots:
        old = old_profiles.get(snapshot.username)
        if old is None or snapshot.collected_at <= old.collected_at:
            continue
        before = {post.post_id: post for post in old.posts}
        after = {post.post_id: post for post in snapshot.posts}
        additions = [post for key, post in after.items() if key not in before]
        new = [post for post in additions if post.published_at and
               datetime.fromisoformat(post.published_at) > datetime.fromisoformat(old.collected_at)]
        new_ids = {post.post_id for post in new}
        interaction_changes = []
        for key in before.keys() & after.keys():
            left, right = before[key], after[key]
            counts = (left.likes, left.comments_count, right.likes, right.comments_count)
            if all(count is not None for count in counts):
                interaction_changes.append((right, right.likes + right.comments_count - left.likes - left.comments_count))
        follower_change = (snapshot.followers_count - old.followers_count
                           if snapshot.followers_count is not None and old.followers_count is not None else None)
        changes = {"brand": snapshot.username, "followers": follower_change,
                   "newly_published": new, "newly_seen_older": [post for post in additions if post.post_id not in new_ids],
                   "shared_metric_changes": sorted(interaction_changes, key=lambda item: -abs(item[1])),
                   "observed_posts": (len(before), len(after))}
        for field in ("products", "campaigns", "themes"):
            old_findings = {f.label: f for f in getattr(strategy_before, field) if snapshot.username in f.brands}
            latest = {f.label: f for f in getattr(strategy_after, field) if snapshot.username in f.brands}
            if field == "themes":
                changes[field] = [(label, old_findings[label].sample_size if label in old_findings else 0,
                                   latest[label].sample_size if label in latest else 0)
                                  for label in sorted(old_findings.keys() | latest.keys())]
            else:
                changes[field] = [value for label, value in latest.items() if label not in old_findings]
        found.append(changes)
    return found
