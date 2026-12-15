"""Run collection and adapt public Instagram evidence to SIGNAL's metric engine."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from time import monotonic
from uuid import uuid4

import pandas as pd

from core.metrics import engagement_rate, metric_values
from core.models import Source
from core.schema import prepare
from live_data import ProviderError, Selection, Snapshot, username_from_url


@dataclass(frozen=True)
class MarketRun:
    id: str
    collected_at: str
    profiles: tuple[str, ...]
    selection: Selection
    snapshots: tuple[Snapshot, ...]
    failures: dict[str, str]
    requests: int
    seconds: float

    def export(self):
        result = asdict(self)
        partial = any(snapshot.pagination_status != "no_more_pages" for snapshot in self.snapshots)
        result["status"] = (
            "failed" if not self.snapshots else "partial" if self.failures or partial else "collected"
        )
        result["coverage"] = {
            snapshot.username: {
                "posts": len(snapshot.posts),
                "first_post": min((post.published_at for post in snapshot.posts if post.published_at), default=None),
                "last_post": max((post.published_at for post in snapshot.posts if post.published_at), default=None),
                "missing": {
                    field: sum(getattr(post, field) is None for post in snapshot.posts)
                    for field in ("published_at", "likes", "comments_count", "views", "caption", "permalink")
                },
            }
            for snapshot in self.snapshots
        }
        return result


def collect_market(provider, urls, selection, progress=lambda *_: None):
    if not 1 <= len(urls) <= 6:
        raise ValueError("Enter one brand and up to five competitors.")
    usernames = tuple(username_from_url(url) for url in urls)
    if len(set(usernames)) != len(usernames):
        raise ValueError("Enter each Instagram profile once.")
    started = monotonic()
    requested_at = datetime.now(timezone.utc).isoformat()
    before = provider.requests_used
    snapshots, failures = {}, {}
    with ThreadPoolExecutor(max_workers=min(len(urls), getattr(provider, "workers", 1))) as pool:
        pending = {pool.submit(provider.collect, url, selection): user for url, user in zip(urls, usernames)}
        for index, future in enumerate(as_completed(pending), 1):
            username = pending[future]
            try:
                snapshots[username] = future.result().snapshot
            except ProviderError as error:
                failures[username] = str(error)
            progress(index, len(urls), username, failures.get(username))
    return MarketRun(
        uuid4().hex, requested_at, usernames, selection, tuple(snapshots[user] for user in usernames if user in snapshots), failures,
        provider.requests_used - before, monotonic() - started,
    )


def post_frame(snapshot):
    columns = ["date", "brand", "platform", "post_id", "caption", "format", "likes", "comments",
               "followers", "permalink", "views", "hashtags", "collected_at"]
    records = [
        (post.published_at, snapshot.username, snapshot.platform, post.post_id, post.caption,
         post.content_format, post.likes, post.comments_count, snapshot.followers_count,
         post.permalink, post.views, " ".join(post.hashtags or ()) or None, post.collected_at)
        for post in snapshot.posts
    ]
    raw = pd.DataFrame(records, columns=columns)
    mapping = {name: name for name in columns[:9]}
    dataset = prepare(Source(snapshot.username, snapshot.username, raw), mapping=mapping, date_mode="iso")
    frame = dataset.frame.copy()
    # Live engagement always requires both counts, even when a whole column is absent.
    frame["interactions"] = frame[["likes", "comments"]].sum(axis=1, min_count=2)
    frame["follower_rate"] = 100 * frame["interactions"] / frame["followers"].where(frame["followers"] > 0)
    for key in columns[9:]:
        frame[key] = raw.loc[frame.index, key]
    frame["data_source"] = snapshot.data_source
    frame["account_id"] = snapshot.account_id
    frame["age_days"] = (
        pd.to_datetime(frame.collected_at, utc=True, format="mixed") - frame.date
    ).dt.total_seconds() / 86400
    return frame


def benchmark(run, frames):
    results = []
    for snapshot, frame in zip(run.snapshots, frames):
        row = {
            "Brand": snapshot.username, "Followers": snapshot.followers_count, "Posts": len(frame),
            "Collection": snapshot.pagination_status,
            "First post (UTC)": frame.date.min(), "Last post (UTC)": frame.date.max(),
            "Median post age (days)": frame.age_days.median(),
        }
        for field, label in (("likes", "Likes"), ("comments", "Comments"), ("interactions", "Public interactions")):
            values = metric_values(frame, field)
            row[label] = values.sum() if len(values) else None
            row[f"{label} measured"] = len(values)
        values = metric_values(frame, "interactions")
        rate, eligible = engagement_rate(frame, "followers")
        row.update({
            "Mean interactions": values.mean(), "Median interactions": values.median(),
            "Mean follower rate (%)": 100 * rate if rate is not None else None,
            "Median follower rate (%)": frame.follower_rate.median(), "Follower rate measured": eligible,
            "Interaction coverage (%)": 100 * len(values) / len(frame) if len(frame) else None,
        })
        dates = frame.date.dropna().dt.normalize()
        days = (dates.max() - dates.min()).days + 1 if len(dates) else None
        row["Posts per week in observed span"] = len(dates) * 7 / days if days else None
        known = frame["format"].dropna().str.lower()
        row["Format measured"] = len(known)
        for label in ("Reel", "Image", "Carousel"):
            row[f"{label} (%)"] = 100 * known.eq(label.lower()).mean() if len(known) else None
        results.append(row)
    return pd.DataFrame(results)


THEMES = {
    "Gaming and esports": r"\bgaming\b|\besports\b|\bpubg\b",
    "Giveaways": r"\bgiveaway\b|\bcontest\b",
    "Offers": r"\bdiscount\b|\boffer\b|\bsale\b",
    "Launches": r"\blaunch\b|\bunveil\b|\bpre.order\b",
    "Features and tutorials": r"\bcamera\b|\bbattery\b|\bhow to\b|\btips\b",
    "Creator collaborations": r"\bcollab\b|\bcollaboration\b|\bpartnered\b",
    "Community": r"\bcommunity\b|\bfans\b",
    "Calls to action": r"\bshop now\b|\blink in bio\b|\bcomment below\b|\bpre.order\b",
    "Seasonal": r"\bdiwali\b|\bchristmas\b|\bfestival\b",
}


def campaign_evidence(posts):
    groups = []
    for label, pattern in THEMES.items():
        matches = posts[posts.caption.str.contains(pattern, case=False, regex=True, na=False)]
        if len(matches):
            groups.append((label, matches))
    dated = posts.dropna(subset=["date"]).copy()
    dated["tag"] = dated.hashtags.fillna("").str.lower().str.split()
    dated = dated.explode("tag").dropna(subset=["tag"]).sort_values("date")
    for (brand, tag), rows in dated.groupby(["brand", "tag"]):
        clusters = rows.date.diff().dt.days.gt(14).cumsum()
        for _, cluster in rows.groupby(clusters):
            if len(cluster) >= 2:
                groups.append((f"{brand} #{tag} · {cluster.date.iloc[0]:%Y-%m-%d}", cluster))
    products = r"(?i)\b(?:Galaxy|Redmi|Poco|Infinix|Realme|OnePlus|iQOO|Note|Hot|Zero|GT)\s+(?:[A-Z]{0,3}\d{1,4}(?:[A-Z]{0,2})?)(?:\s+(?:Pro|Plus|Ultra|Max))?\b"
    mentions = posts.caption.str.findall(products).explode().dropna().str.lower()
    for product, rows in mentions.groupby(mentions):
        matched = posts.loc[rows.index.unique()]
        if len(matched) >= 2:
            groups.append((f"Product mention · {product}", matched))
    return groups


def evidence_links(posts, limit=3):
    return [
        f"[{row.brand} · {row.post_id}]({row.permalink})"
        for row in posts.dropna(subset=["permalink"]).head(limit).itertuples()
    ]


def engagement_patterns(posts):
    rows = []
    for brand, group in posts.dropna(subset=["interactions"]).groupby("brand"):
        group = group.sort_values("interactions", ascending=False)
        counts = group.interactions
        total = counts.sum()
        q1, q3 = counts.quantile([.25, .75])
        spread = q3 - q1
        fence = q3 + 3 * spread
        outliers = group[counts.gt(fence)] if len(group) >= 5 and spread > 0 else group.iloc[:0]
        rows.append({
            "brand": brand, "posts": len(group), "total": total, "mean": counts.mean(),
            "median": counts.median(), "top_share": counts.iloc[0] / total if total else None,
            "top": group.head(1), "outliers": outliers,
        })
    return rows


def campaign_performance(posts):
    rows = []
    for label, group in campaign_evidence(posts):
        measured = group.dropna(subset=["interactions"]).sort_values("interactions", ascending=False)
        if len(measured) >= 2:
            rows.append((label, measured, measured.interactions.median()))
    return sorted(rows, key=lambda row: row[2], reverse=True)


def _age_readout(measured):
    for low, high in ((2, 7), (7, 14), (14, 30)):
        cohort = measured.loc[measured.age_days.between(low, high, inclusive="left")]
        peers = cohort.groupby("brand").interactions.agg(["count", "median"])
        peers = peers[peers["count"] >= 5].sort_values("median", ascending=False)
        if len(peers) >= 2:
            figures = ", ".join(f"{brand} {row['median']:,.0f} (n={int(row['count'])})" for brand, row in peers.iterrows())
            return f"Among posts aged {low}–{high - 1} days at collection, median interactions were {figures}. " + " ".join(
                evidence_links(cohort[cohort.brand.eq(peers.index[0])])
            )
    return "A matched-age comparison needs five measured posts per brand in a shared age group."


def briefing(run, posts):
    measured = posts.dropna(subset=["interactions"]).sort_values("interactions", ascending=False)
    patterns = engagement_patterns(posts)
    campaigns = campaign_performance(posts)
    primary = run.profiles[0]
    period = (f"{run.selection.start:%d %b}–{run.selection.end:%d %b %Y} (UTC)" if run.selection.start
              else f"up to {run.selection.limit} recent posts per account")
    lines = ["# Market briefing", "### Market at a glance",
             f"{len(posts):,} sampled posts across {posts.brand.nunique()} brands · {period}."]
    if not measured.empty:
        lines.append(f"{int(measured.interactions.sum()):,} public interactions across "
                     f"{len(measured):,} posts with both likes and comments.")
    lines.append("### What drove performance")
    for pattern in patterns:
        brand, top = pattern["brand"], pattern["top"]
        share = pattern["top_share"]
        observation = (f"**@{brand}** recorded {int(pattern['total']):,} interactions across {pattern['posts']} measured "
                       f"posts. The typical post (median) received {pattern['median']:,.0f}. The mean was {pattern['mean']:,.0f}.")
        if share is not None and share >= .40:
            observation += (f" One post contributed {int(top.interactions.iloc[0]):,} interactions "
                            f"({share:.0%} of the brand’s measured total). Use the median to assess typical performance.")
        if not pattern["outliers"].empty:
            observation += f" {len(pattern['outliers'])} unusually high post(s) exceeded the upper outlier fence."
        links = evidence_links(top) + evidence_links(pattern["outliers"].iloc[1:], 2)
        lines.append(observation + " " + " ".join(links))
    lines.append(_age_readout(measured))
    lines.append("### Campaigns and competitor strategy")
    if campaigns:
        for label, group, median in campaigns[:3]:
            lines.append(f"**{label}** · median {median:,.0f} interactions across {len(group)} measured posts. "
                         + " ".join(evidence_links(group, 2)))
    else:
        lines.append("The sample has fewer than two measured posts in each identified campaign group.")
    competitors = posts[~posts.brand.eq(primary)]
    themes = [(label, group) for label, group in campaign_evidence(competitors) if label in THEMES]
    for label, group in sorted(themes, key=lambda item: -len(item[1]))[:2]:
        formats = group["format"].value_counts()
        format_note = f" Most common known format: {formats.index[0]}." if len(formats) else ""
        lines.append(f"Competitor captions frequently mentioned **{label.lower()}** ({len(group)} posts)."
                     + format_note + " " + " ".join(evidence_links(group, 2)))
    lines.append("### What to test next")
    own = measured[measured.brand.eq(primary)]
    if len(own):
        top = own.head(1)
        seed = next((label for label, group in campaign_evidence(top) if label in THEMES), None)
        fmt = top["format"].iloc[0]
        fmt = str(fmt).lower() if pd.notna(fmt) else "post"
        angle = seed.lower() if seed else "the same message as the leading post"
        lines.append(f"Test two {fmt} variants for @{primary} using {angle}. Keep format and publishing slot "
                     "similar. Change the opening message in one variant. Compare likes plus comments after "
                     "72 hours against the control and repeat before scaling. "
                     + " ".join(evidence_links(top)))
    if themes:
        label, group = max(themes, key=lambda item: len(item[1]))
        lines.append(f"Test whether a {label.lower()} angle works for @{primary}. Pair a post using that angle "
                     "with a product-only control for the same device and format. Review the 72-hour median across "
                     "repeated pairs. " + " ".join(evidence_links(group, 2)))
    lines.append("### How to read this sample")
    lines.append("Campaign labels come from captions and hashtags. Public interactions may include paid promotion. "
                 "Follower-normalized rates use current follower counts. Check each account’s coverage before comparing totals.")
    if run.failures:
        lines.append("Unavailable profiles: " + ", ".join(run.failures))
    return "\n\n".join(lines)
