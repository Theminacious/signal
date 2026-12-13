"""Map common export schemas and build documented, analysis-ready datasets."""

import re

import numpy as np
import pandas as pd

from core.dates import DateMode, parse_dates
from core.models import Dataset, DatasetKind, Issue, Source

ALIASES = {
    "date": ("published_at", "timestamp", "posted_at", "post_date", "datetime", "created_at", "publish_date", "day"),
    "post_id": ("post_identifier", "publication_id", "post_url", "media_id", "content_id", "id"),
    "platform": ("channel", "social_network", "network", "source_platform"),
    "brand": ("account", "account_name", "profile", "page", "brand_name"),
    "campaign": ("campaign_name", "initiative"),
    "format": ("content_type", "media_type", "post_type", "asset_type"),
    "category": ("topic", "content_category", "content_pillar", "pillar"),
    "caption": ("description", "post_text", "copy", "post_caption"),
    "comment_text": ("comment", "feedback", "review", "review_text", "message", "response", "audience_comment"),
    "sentiment": ("sentiment_label", "existing_sentiment"),
    "likes": ("reactions", "total_likes", "like_count", "likes_count"),
    "comments": ("replies", "comment_count", "comments_count", "total_comments"),
    "shares": ("reposts", "share_count", "total_shares", "shares_count"),
    "saves": ("bookmarks", "save_count", "total_saves"),
    "engagement": ("total_engagement", "engagements", "interactions", "total_interactions"),
    "reach": ("accounts_reached", "post_reach", "unique_reach"),
    "impressions": ("total_impressions", "post_impressions"),
    "views": ("video_views", "total_views", "plays"),
    "followers": ("follower_count", "followers_count", "total_followers"),
    "reported_rate": ("engagement_rate", "engagement_rate_pct", "engagement_rate_percent", "engagement_pct"),
}
INTERACTIONS = ("likes", "comments", "shares", "saves")
COUNTS = (*INTERACTIONS, "engagement", "reach", "impressions", "views", "followers")
MISSING = {"", "-", "—", "n/a", "na", "nan", "null", "none", "#n/a", "not available"}
PLATFORMS = {
    "ig": "Instagram", "instagram": "Instagram", "insta": "Instagram",
    "fb": "Facebook", "facebook": "Facebook", "youtube": "YouTube", "yt": "YouTube",
    "tiktok": "TikTok", "tik tok": "TikTok", "twitter": "X", "x": "X", "linkedin": "LinkedIn",
}
FORMATS = {
    "reels": "Reel", "reel": "Reel", "carousel": "Carousel", "carousels": "Carousel",
    "photo": "Image", "image": "Image", "images": "Image", "static image": "Image",
    "videos": "Video", "video": "Video", "stories": "Story", "story": "Story",
    "short": "Short", "shorts": "Short",
}
NUMBER = re.compile(r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+)\s*([kmb%]?)", re.I)



def normalize_name(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().casefold()).strip("_")


def detect_mapping(columns) -> dict[str, str]:
    normalized = {}
    for column in columns:
        normalized.setdefault(normalize_name(column), column)
    mapping = {}
    for field, aliases in ALIASES.items():
        for alias in (field, *aliases):
            if alias in normalized and normalized[alias] not in mapping.values():
                mapping[field] = normalized[alias]
                break
    return mapping


def infer_kind(source: Source, mapping: dict) -> DatasetKind:
    if source.kind_hint:
        return source.kind_hint
    if "comment_text" in mapping and not set(INTERACTIONS + ("engagement", "reach")) & mapping.keys():
        return "Audience comments"
    if "competitor" in source.name.casefold():
        return "Competitor performance"
    if "campaign" in source.name.casefold() and "campaign" in mapping:
        return "Campaign performance"
    if set(COUNTS) & mapping.keys():
        return "Brand performance"
    return "General marketing data"


def text_value(value):
    if pd.isna(value):
        return None
    clean = str(value).strip()
    return clean if clean.casefold() not in MISSING else None


def parse_numeric(value, *, percentage=False, bare_percent=False):
    clean = text_value(value)
    if clean is None:
        return np.nan
    match = NUMBER.fullmatch(clean)
    if not match:
        return np.nan
    number, suffix = match.groups()
    number = float(number.replace(",", ""))
    if percentage:
        if suffix == "%" or (not suffix and bare_percent):
            number /= 100
        elif suffix:
            return np.nan
    else:
        if suffix == "%":
            return np.nan
        number *= {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[suffix.casefold()]
    return number if np.isfinite(number) else np.nan


def _common_label(values, aliases):
    lowered = values.str.replace(r"\s+", " ", regex=True).str.casefold()
    labels = {}
    for key, label in zip(lowered.dropna(), values[lowered.notna()]):
        labels.setdefault(key, label)
    return lowered.map(labels | aliases)


def prepare(
    source: Source, mapping=None, kind=None, *, date_mode: DateMode = "auto", confirm_dates: bool = False,
) -> Dataset:
    raw = source.raw
    mapping = dict(detect_mapping(raw.columns) if mapping is None else mapping)
    if set(mapping) - ALIASES.keys() or any(column not in raw for column in mapping.values()):
        raise ValueError("Select an existing source column for each mapped field.")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Map each source column to at most one field.")
    kind = kind or infer_kind(source, mapping)
    issues = []

    def alert(name, detail, correction):
        issues.append(Issue(name, detail, correction))

    if raw.empty:
        alert("Empty dataset", "No data rows were imported.", "Add source records below the header.")
    if not mapping:
        alert("Unrecognized schema", "No analytical fields are mapped.", "Map a date and performance counts, or a comment-text field.")
    duplicate = raw.duplicated(keep="first") if len(raw.columns) else pd.Series(False, index=raw.index)
    if duplicate.any():
        alert("Exact duplicate rows", f"{duplicate.sum():,} duplicate rows were excluded.",
              "Verify whether identical rows are repeat exports or distinct records without unique IDs.")
    rows = raw.loc[~duplicate]
    clean = pd.DataFrame(index=rows.index)
    missing, invalid = {}, {}
    ambiguous_rows = ()
    for field, column in mapping.items():
        values = rows[column].map(text_value).astype("string")
        present = values.notna()
        if missing_count := int((~present).sum()):
            missing[field] = missing_count
        if field == "date":
            dates = parse_dates(rows[column], values, date_mode, epoch=source.excel_epoch)
            ambiguous_rows = tuple(map(int, values.index[dates.ambiguous]))
            if ambiguous_rows and not confirm_dates:
                # Keep previews honest until the dataset owner saves an interpretation.
                clean[field] = dates.values.mask(dates.ambiguous)
                clean["has_time"] = dates.timed & ~dates.ambiguous
                alert("Ambiguous dates require confirmation",
                      f"{len(ambiguous_rows):,} rows can be read as day-first or month-first.",
                      "Choose the date format and confirm the preview in Column mapping before auditing this source.")
            else:
                clean[field] = dates.values
                clean["has_time"] = dates.timed
                if ambiguous_rows and date_mode in ("auto", "iso", "excel"):
                    alert("Ambiguous dates excluded",
                          f"{len(ambiguous_rows):,} ambiguous rows were excluded from date-based calculations.",
                          "Choose Day first or Month first if the source uses that format.")
            if invalid_count := int((present & clean[field].isna() & ~dates.ambiguous).sum()):
                alert("Invalid or incomplete dates", f"{invalid_count:,} dates were excluded from date-based analyses.",
                      "Export dates as ISO 8601. Include offsets for local publishing times.")
        elif field in (*COUNTS, "reported_rate"):
            parsed = values.map(lambda value: parse_numeric(
                value, percentage=field == "reported_rate",
                bare_percent=normalize_name(column).endswith(("_pct", "_percent")),
            )).astype(float)
            if count := int((present & (parsed.isna() | (parsed < 0))).sum()):
                invalid[field] = count
            clean[field] = parsed.where(parsed >= 0)
        elif field in ("platform", "format", "brand", "category", "campaign"):
            clean[field] = _common_label(values, PLATFORMS if field == "platform" else FORMATS if field == "format" else {})
            if field == "platform":
                spellings = pd.DataFrame({"raw": values, "platform": clean[field]}).dropna()
                if spellings.groupby("platform")["raw"].nunique().gt(1).any():
                    alert("Platform aliases normalized", "Multiple source spellings resolved to the same platform.",
                          "Standardize platform fields at export.")
        else:
            clean[field] = values
    if missing:
        alert("Missing values", ", ".join(f"{field} ({count:,})" for field, count in missing.items()),
              "Fill available fields at the source. Missing values are excluded from the respective calculation.")
    if invalid:
        alert("Invalid or negative metrics", ", ".join(f"{field} ({count:,})" for field, count in invalid.items()),
              "Check number formats and supply nonnegative count values.")
    if "post_id" in clean and kind != "Audience comments":
        # IDs are scoped to the account and platform when these fields are available.
        keys = [field for field in ("platform", "brand", "post_id") if field in clean]
        identified = clean[clean["post_id"].notna()]
        repeated = identified[identified.duplicated(keys, keep=False)]
        if len(repeated):
            alert("Conflicting post IDs", f"{len(repeated):,} rows with repeated scoped IDs were excluded.",
                  "Export one snapshot per post, or remove a mapping that points to a parent or campaign ID.")
            clean = clean.drop(index=repeated.index)
    components = tuple(field for field in INTERACTIONS if field in clean and clean[field].notna().any())
    if "engagement" in clean and clean["engagement"].notna().any():
        if components:
            alert("Multiple engagement definitions", "Reported engagement and component counts are both present.",
                  "Calculations use reported engagement. Composition uses rows complete for all mapped components.")
        components = ("engagement",)
    if components:
        clean["interactions"] = clean[list(components)].sum(axis=1, min_count=len(components))
        if not clean["interactions"].notna().any():
            alert("No complete engagement rows", "No row has all fields required by the selected engagement definition.",
                  "Map a consistent set of components or provide a reported total.")
        if components != ("engagement",) and len(components) < 4:
            alert("Partial engagement definition", f"Engagement uses {' + '.join(components)}.",
                  "Only compare exports using the same engagement fields.")
    if "reported_rate" in clean:
        alert("Source rate has an unverified denominator", "Imported rates are shown in normalized previews.",
              "Provide reach, impressions, or followers to calculate documented rates.")
    if "views" in clean:
        alert("Views are a separate metric", "Views were kept separate from impressions and reach.",
              "Map each measurement to its own field.")
    if "date" in clean:
        covered = clean["date"].dropna().dt.normalize()
        if not len(covered) or (covered.max() - covered.min()).days < 59:
            alert("Missing default comparison coverage", "The time span is too short for two 30-day comparison windows.",
                  "Select shorter windows if supported or import earlier dates and confirm both intervals are complete.")
        if len(covered):
            gaps = (covered.max() - covered.min()).days + 1 - covered.nunique()
            if gaps:
                alert("Days without records", f"{gaps:,} calendar days within the export have no rows.",
                      "Confirm whether these were days without posts or missing export data.")
    for metric in ("interactions", "reach", "impressions", "views"):
        if metric in clean:
            values = clean[metric].dropna()
            if len(values) >= 12 and values.median() > 0 and values.max() > values.median() * 20:
                alert("Unusually large observations", f"A {metric} value exceeds 20 times its median.",
                      "Verify the source row before attributing the spike to content performance.")
    if len(clean) < 12:
        alert("Limited sample", f"{len(clean):,} usable rows. Some rules require larger samples.",
              "Extend the export or use this dataset for qualitative review.")
    if kind == "Audience comments" and "comment_text" not in clean:
        alert("Audience text unavailable", "The comment text field is unmapped.", "Map the column containing audience text.")
    return Dataset(source, kind, mapping, clean, tuple(issues), components, date_mode, confirm_dates, ambiguous_rows)
