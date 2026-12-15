"""Print one public Instagram snapshot as JSON."""

import argparse
import json
from dataclasses import asdict, fields
from time import monotonic

from live_data import Post, ProviderError, username_from_url
from live_data.config import configured_provider


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile_url", nargs="?", help="HTTPS Instagram profile URL")
    parser.add_argument("--check", action="store_true", help="Validate the configured calling account")
    args = parser.parse_args()
    if args.check == bool(args.profile_url):
        parser.error("Choose either --check or a profile URL.")
    try:
        provider = configured_provider()
        if args.check:
            provider.check_credentials()
            print("Meta confirmed access to the configured Instagram calling account.")
            return
        username_from_url(args.profile_url)
        start = monotonic()
        collection = provider.collect(args.profile_url)
        elapsed = monotonic() - start
    except (ValueError, ProviderError) as error:
        parser.exit(1, f"{error}\n")
    snapshot = collection.snapshot
    print(json.dumps({
        **asdict(collection),
        "execution_seconds": round(elapsed, 3),
        "missing_fields": {
            "profile": ["followers_count"] if snapshot.followers_count is None else [],
            "posts": {
                field.name: sum(getattr(post, field.name) is None for post in snapshot.posts)
                for field in fields(Post)
            },
        },
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
