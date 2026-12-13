"""Structured scope shared by the planner, investigation controls, and reports."""

from datetime import date
import re
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, WithJsonSchema, model_validator
from typing_extensions import Annotated

from core.content import categorized

Dimension = Literal["platform", "format", "campaign", "brand", "category"]
Metric = Literal["interactions", "reach", "impressions", "views", "likes", "comments", "shares", "saves", "followers"]
Operation = Literal[
    "aggregate", "format", "standouts", "campaign", "anomaly", "concentration",
    "publishing", "composition", "deterioration", "platform", "category", "competitor", "audience",
    "rank", "breakdown", "compare",
]
FilterValue = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
DIMENSIONS = {
    "platform": "Platform", "format": "Content format", "campaign": "Campaign", "brand": "Brand or account",
    "category": "Content category",
}
METRICS = {
    "interactions": "Engagement", "reach": "Reach", "impressions": "Impressions", "views": "Views",
    "likes": "Likes", "comments": "Comments", "shares": "Shares", "saves": "Saves", "followers": "Followers",
}
SCOPED_OPERATIONS = {
    "rank": "Rank individual posts",
    "breakdown": "Compare grouped results",
    "compare": "Compare periods",
}
FilterMap = Annotated[dict[Dimension, list[FilterValue]], WithJsonSchema({
    "type": "object",
    "properties": {field: {"type": "array", "items": {"type": "string"}, "maxItems": 50}
                   for field in DIMENSIONS},
    "additionalProperties": False,
})]


class ScopeError(ValueError):
    """An audit cannot be executed on the requested scope."""


class Period(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: date
    end: date

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start > self.end:
            raise ValueError("The period end must be on or after its start.")
        return self

    def describe(self):
        return f"{self.start.isoformat()} to {self.end.isoformat()}"


class InvestigationSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operations: list[Operation] = Field(max_length=16)
    filters: FilterMap = Field(default_factory=dict, max_length=5)
    metrics: list[Metric] = Field(default_factory=list, max_length=9)
    date_start: date | None = None
    date_end: date | None = None
    last_days: int | None = Field(default=None, ge=1, le=730)
    direction: Literal["descending", "ascending"] = "descending"
    limit: int = Field(default=10, ge=1, le=100)
    group_by: list[Dimension] = Field(default_factory=list, max_length=3)
    statistic: Literal["total", "median", "mean"] = "total"
    comparison_days: int | None = Field(default=None, ge=7, le=180)
    calendar_months: bool = False
    previous_period: Period | None = None
    current_period: Period | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if any(len(values) > 50 for values in self.filters.values()):
            raise ValueError("Select up to 50 values for each filter.")
        if self.date_start and self.date_end and self.date_start > self.date_end:
            raise ValueError("The date range end must be on or after its start.")
        if self.last_days and (self.date_start or self.date_end):
            raise ValueError("Choose either a relative date range or explicit dates.")
        if bool(self.previous_period) != bool(self.current_period):
            raise ValueError("Enter both explicit comparison periods.")
        if self.previous_period and self.current_period:
            if self.previous_period.end >= self.current_period.start:
                raise ValueError("Comparison periods must be consecutive in order and must not overlap.")
            if self.calendar_months or self.comparison_days:
                raise ValueError("Use one comparison mode.")
            if self.last_days or self.date_start or self.date_end:
                raise ValueError("Explicit comparison periods already define the date scope.")
        if self.calendar_months and self.comparison_days:
            raise ValueError("Use one comparison mode.")
        return self

    @property
    def filters_rows(self):
        return bool(any(self.filters.values()) or self.date_start or self.date_end or self.last_days or self.previous_period)

    @property
    def focused(self):
        return self.filters_rows or bool(self.metrics or self.group_by or set(self.operations) & SCOPED_OPERATIONS.keys())

    def summary(self, *, days=30, anchor=None):
        lines = [
            ("Investigation type", "Focused investigation" if self.focused else "Full audit" if len(self.operations) >= 11 else "Targeted checks"),
            ("Filters", " · ".join(f"{DIMENSIONS[key]} = {', '.join(values)}" for key, values in self.filters.items() if values)
             or "All matching values in selected data sources"),
            ("Selected metrics", ", ".join(METRICS[field] for field in self.metrics) or "Eligible metrics for each enabled rule"),
        ]
        if self.previous_period:
            lines.append(("Date scope (UTC)", f"{self.previous_period.describe()} and {self.current_period.describe()}"))
        elif self.last_days:
            text = f"Last {self.last_days} days through the latest eligible export date"
            if anchor is not None:
                text = (
                    f"{(anchor - pd.Timedelta(days=self.last_days - 1)).date()} to {anchor.date()} "
                    f"(last {self.last_days} days through latest eligible date {anchor.date()})"
                )
            lines.append(("Date scope (UTC)", text))
        elif self.date_start or self.date_end:
            lines.append(("Date scope (UTC)", f"{self.date_start or 'Earliest available'} to {self.date_end or 'Latest available'}"))
        else:
            lines.append(("Date scope (UTC)", "All available dates"))
        if set(self.operations) & {"compare", "aggregate", "composition", "deterioration"}:
            comparison = (
                "Explicit periods shown above" if self.previous_period else
                "Two completed calendar months" if self.calendar_months else f"Two adjacent {self.comparison_days or days}-day windows"
            )
            lines.append(("Comparison", comparison))
        if self.group_by:
            lines.append(("Grouping", ", ".join(DIMENSIONS[field] for field in self.group_by)))
        if "breakdown" in self.operations:
            metric_text = ", ".join(METRICS[field] for field in self.metrics) or "the selected metric"
            aggregation = f"{self.statistic.capitalize()} {metric_text} per group"
            if self.statistic == "total":
                aggregation += " (default when no aggregation is specified)"
            lines.append(("Aggregation", aggregation))
        if {"rank", "breakdown"} & set(self.operations):
            subject = "groups" if "breakdown" in self.operations else "posts"
            lines.append(("Order and limit", f"{self.direction.capitalize()} · up to {self.limit} {subject} per metric and source"))
        return lines


def normalize_value(value):
    return re.sub(r"\s+", " ", value.strip()).casefold()


def source_frames(datasets, overrides=None, ai_categories=None):
    return {
        data.id: categorized(data, (overrides or {}).get(data.id), (ai_categories or {}).get(data.id))
        for data in datasets
    }


def scope_catalog(frames):
    catalog = {field: {} for field in DIMENSIONS}
    for frame in frames.values():
        for field in DIMENSIONS.keys() & set(frame):
            for value in frame[field].dropna().unique():
                text = str(value).strip()
                if text and len(text) <= 200:
                    catalog[field].setdefault(normalize_value(text), text)
    return {field: sorted(values.values(), key=str.casefold) for field, values in catalog.items()}


def source_scope_error(frame, spec):
    missing = [DIMENSIONS[field] for field, values in spec.filters.items() if values and field not in frame]
    if missing:
        return "Missing filter fields: " + ", ".join(missing) + "."
    needs_dates = spec.date_start or spec.date_end or spec.last_days or spec.previous_period
    if needs_dates and ("date" not in frame or not frame["date"].notna().any()):
        return "A valid date field is required for the selected date scope."
    return None


def matching_rows(frame, spec, anchor):
    if source_scope_error(frame, spec):
        return frame.iloc[0:0]
    for field, values in spec.filters.items():
        if values:
            normalized = {normalize_value(value) for value in values}
            column = frame[field].astype("string").str.strip().str.replace(r"\s+", " ", regex=True).str.casefold()
            frame = frame[column.isin(normalized)]
    if spec.date_start or spec.date_end or spec.last_days or spec.previous_period:
        dates = frame["date"].dt.normalize()
        if spec.previous_period:
            periods = (spec.previous_period, spec.current_period)
            mask = pd.Series(False, index=frame.index)
            for period in periods:
                mask |= dates.between(pd.Timestamp(period.start, tz="UTC"), pd.Timestamp(period.end, tz="UTC"))
            return frame.loc[mask]
        start, end = spec.date_start, spec.date_end
        if spec.last_days:
            if anchor is None:
                return frame.iloc[0:0]
            start, end = (anchor - pd.Timedelta(days=spec.last_days - 1)).date(), anchor.date()
        mask = dates.notna()
        if start:
            mask &= dates >= pd.Timestamp(start, tz="UTC")
        if end:
            mask &= dates <= pd.Timestamp(end, tz="UTC")
        frame = frame.loc[mask]
    return frame
