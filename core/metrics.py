"""Metric definitions and coverage-aware equal-length comparison windows."""

from dataclasses import dataclass

import pandas as pd

DENOMINATORS = ("reach", "impressions", "followers")
METRIC_LABELS = {
    "interactions": "Engagement", "reach": "Reach", "impressions": "Impressions",
    "views": "Views", "shares": "Shares", "saves": "Saves",
}


@dataclass(frozen=True)
class Windows:
    previous: pd.DataFrame
    current: pd.DataFrame
    previous_label: str
    current_label: str
    previous_days: int
    current_days: int

    @property
    def label(self):
        return f"{self.previous_label} vs {self.current_label} (UTC)"


def change(previous, current):
    return (current - previous) / previous if previous > 0 else None


def metric_values(frame, metric):
    if metric not in frame:
        return pd.Series(dtype=float)
    return frame[metric].dropna()


def engagement_rate(frame: pd.DataFrame, denominator: str):
    """Return ratio of sums and matched-row count using positive denominators."""
    if denominator not in DENOMINATORS:
        raise ValueError("Choose reach, impressions, or followers.")
    if {"interactions", denominator} - set(frame):
        return None, 0
    pairs = frame[["interactions", denominator]].dropna()
    pairs = pairs.loc[pairs[denominator] > 0]
    if pairs.empty:
        return None, 0
    return float(pairs["interactions"].sum() / pairs[denominator].sum()), len(pairs)


def overview_metrics(frame, selected=None):
    rows = []
    for field, label in (METRIC_LABELS if selected is None else selected).items():
        values = metric_values(frame, field)
        if not values.empty:
            rows.append({
                "Metric": label, "Total": float(values.sum()), "Mean per row": float(values.mean()),
                "Median per row": float(values.median()), "Rows": len(values),
                "Coverage": len(values) / len(frame),
            })
    return pd.DataFrame(rows)


def period_windows(frame, days=30, calendar_months=False, explicit=None):
    if "date" not in frame or not frame["date"].notna().any():
        return None
    dates = frame["date"].dt.normalize()
    if explicit:
        before, after = explicit
        start, split = pd.Timestamp(before.start, tz="UTC"), pd.Timestamp(before.end, tz="UTC")
        current, end = pd.Timestamp(after.start, tz="UTC"), pd.Timestamp(after.end, tz="UTC")
        return Windows(
            frame.loc[dates.between(start, split)], frame.loc[dates.between(current, end)],
            before.describe(), after.describe(), (split - start).days + 1, (end - current).days + 1,
        )
    end = dates.max() + pd.Timedelta(days=1)
    if calendar_months:
        end = end.replace(day=1)
        split = end - pd.DateOffset(months=1)
        start = split - pd.DateOffset(months=1)
    else:
        split = end - pd.Timedelta(days=days)
        start = split - pd.Timedelta(days=days)
    if dates.min() > start:
        return None

    def label(first, stop):
        return f"{first:%Y-%m-%d} to {stop - pd.Timedelta(days=1):%Y-%m-%d}"

    return Windows(
        frame.loc[(dates >= start) & (dates < split)], frame.loc[(dates >= split) & (dates < end)],
        label(start, split), label(split, end), (split - start).days, (end - split).days,
    )


def adequate(frame, metric, *, minimum, completeness=0.8):
    return len(frame) > 0 and len(metric_values(frame, metric)) >= max(minimum, completeness * len(frame))


def compare_groups(frame, grouping, metric, minimum=5, completeness=0.8):
    if grouping not in frame or metric not in frame:
        return pd.DataFrame()
    grouped = frame.groupby(grouping, dropna=True)[metric]
    table = grouped.agg(Rows="count", Published="size", Median="median", Mean="mean", Total="sum")
    result = table.loc[(table["Rows"] >= minimum) & (table["Rows"] >= table["Published"] * completeness)]
    result = result.reset_index(names="Group")
    result["Group"] = result["Group"].astype("string")
    return result.sort_values(["Median", "Group"], ascending=[False, True], ignore_index=True)


def frequency(frame):
    if "date" not in frame:
        return None
    dates = frame["date"].dropna().dt.normalize()
    if dates.empty:
        return None
    return len(dates) * 7 / ((dates.max() - dates.min()).days + 1)
