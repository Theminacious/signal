"""Local audience themes and same-platform, compatible competitor comparisons."""

import re
from dataclasses import dataclass

import pandas as pd

from core.metrics import frequency, metric_values
from core.models import Dataset

THEMES = {
    "Software updates": (r"update|security patch|android|firmware", "Publish an update-status FAQ with device-specific timelines."),
    "Battery and charging": (r"batter(?:y|ies)|charg(?:e|er|ing)|drain", "Collect device and usage details in a pinned support thread."),
    "Availability and pricing": (r"stock|available|availability|price|cost|buy|store", "Pin availability and pricing links by region."),
    "Camera experience": (r"camera|selfie|photo|night mode", "Share a camera guide and collect examples from affected devices."),
    "Gaming and heat": (r"gaming|gameplay|fps|heat|hot|overheat|lag", "Ask for game, settings and session length in a feedback form."),
    "Service and repairs": (r"support|service|repair|warranty|replacement", "Publish an escalation route and track unresolved cases."),
}
COMPLAINT = re.compile(r"\b(bad|broken|issue|problem|drain\w*|overheat\w*|lag\w*|crash\w*|slow|worst|delay\w*)\b", re.I)
POSITIVE = re.compile(r"\b(love|great|excellent|awesome|amazing|smooth|thanks|good)\b", re.I)
REQUEST = re.compile(r"\b(please add|wish|feature request|would love|could you add|please include)\b", re.I)
QUESTION = re.compile(r"^(when|where|how|what|why|can|does|is|will)\b", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
PHONE = re.compile(r"(?<!\w)(?:\+?\d[\s().-]*){8,15}(?!\w)")
HANDLE = re.compile(r"(?<!\w)@[\w.]+")
LINK = re.compile(r"https?://\S+|www\.\S+", re.I)


def redact(text):
    for regex, replacement in ((LINK, "[link]"), (EMAIL, "[email]"), (PHONE, "[number]"), (HANDLE, "[handle]")):
        text = regex.sub(replacement, text)
    return text


@dataclass(frozen=True)
class AudienceProfile:
    records: pd.DataFrame
    counts: pd.DataFrame


def audience_profile(dataset):
    frame = dataset.frame
    if "comment_text" not in frame:
        return AudienceProfile(pd.DataFrame(), pd.DataFrame())
    rows = []
    patterns = [(name, re.compile(rf"\b(?:{pattern})\b", re.I)) for name, (pattern, _) in THEMES.items()]
    for row, text in frame["comment_text"].dropna().items():
        names = [name for name, pattern in patterns if pattern.search(text)] or ["Other"]
        negative, positive = bool(COMPLAINT.search(text)), bool(POSITIVE.search(text))
        sentiment = "Mixed" if negative and positive else "Negative cue" if negative else "Positive cue" if positive else "Unclear"
        supplied = frame.at[row, "sentiment"] if "sentiment" in frame else None
        if pd.notna(supplied):
            sentiment = f"{supplied} (source label)"
        intents = []
        if "?" in text or QUESTION.search(text):
            intents.append("Question")
        if REQUEST.search(text):
            intents.append("Feature request")
        if negative:
            intents.append("Complaint cue")
        if positive:
            intents.append("Positive feedback cue")
        for theme in names:
            rows.append({
                "Source row": int(row), "Theme": theme, "Comment": redact(text),
                "Intent": ", ".join(intents) or "General feedback", "Sentiment": sentiment,
            })
    records = pd.DataFrame(rows)
    if records.empty:
        return AudienceProfile(records, pd.DataFrame())
    counts = records.groupby("Theme")["Source row"].nunique().rename("Comments").reset_index()
    counts = counts.sort_values(["Comments", "Theme"], ascending=[False, True], ignore_index=True)
    counts["Suggested action"] = counts["Theme"].map(lambda name: THEMES[name][1] if name in THEMES else "Review uncategorized feedback for emerging themes.")
    return AudienceProfile(records, counts)


def competitor_profiles(brand: Dataset, competitor: Dataset, *, comparable=False, requested=()):
    if any("platform" not in dataset.frame for dataset in (brand, competitor)):
        return pd.DataFrame(), pd.DataFrame()
    own, peer = brand.frame, competitor.frame
    shared = set(own["platform"].dropna()) & set(peer["platform"].dropna())
    rows, mix = [], []
    for platform in sorted(shared):
        accounts = []
        for dataset in (brand, competitor):
            part = dataset.frame[dataset.frame["platform"].eq(platform)]
            grouping = part.groupby("brand", dropna=False) if "brand" in part else [(dataset.name, part)]
            for account, group in grouping:
                name = str(account) if pd.notna(account) else dataset.name
                dates = group["date"].dt.normalize() if "date" in group else pd.Series(pd.NaT, index=group.index)
                accounts.append((dataset, name, group, dates))
        overlap = None
        if comparable and all(dates.notna().mean() >= 0.8 for _, _, _, dates in accounts):
            start = max(dates.min() for _, _, _, dates in accounts)
            end = min(dates.max() for _, _, _, dates in accounts)
            if end >= start:
                overlap = start, end
        fields = sorted(set(own) & set(peer) & {"likes", "comments", "shares", "saves"})
        if brand.components and brand.components == competitor.components and brand.components != ("engagement",):
            fields.append("interactions")
        if requested:
            fields = [field for field in fields if field in requested]
            if not overlap or not fields:
                continue
        for dataset, name, group, dates in accounts:
            summary = {"Dataset": dataset.name, "Account": name, "Platform": platform, "Rows": len(group),
                       "Dated rows per week": frequency(group),
                       "Start (UTC)": dates.min().date() if dates.notna().any() else None,
                       "End (UTC)": dates.max().date() if dates.notna().any() else None}
            if overlap:
                start, end = overlap
                matched = group.loc[dates.between(start, end)]
                summary["Metric comparison start"] = start.date()
                summary["Metric comparison end"] = end.date()
                for field in fields:
                    values = metric_values(matched, field)
                    summary[f"Median {field}"] = values.median() if len(values) >= max(5, len(matched) * 0.8) else None
                    summary[f"{field} rows"] = len(values)
            rows.append(summary)
            for field, label in (("format", "Format"), ("category", "Category"), ("campaign", "Campaign")):
                if field in group:
                    for value, count in group[field].value_counts().items():
                        mix.append({
                            "Dataset": dataset.name, "Account": name, "Platform": platform, "Dimension": label,
                            "Value": value, "Rows": count, "Share of rows": count / len(group),
                        })
    summary = pd.DataFrame(rows)
    if requested and (summary.empty or not any(
        column.startswith("Median ") and summary[column].notna().any() for column in summary
    )):
        return pd.DataFrame(), pd.DataFrame()
    return summary, pd.DataFrame(mix)
