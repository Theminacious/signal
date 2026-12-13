"""Transparent category classification and content portfolio summaries."""

import re

import pandas as pd

from core.metrics import DENOMINATORS
from core.models import Dataset

CATEGORY_RULES = {
    "Product launches": r"launch|unveil|first look|introduc(?:e|ing)|new release",
    "Gaming": r"gaming|gameplay|esports|fps|frame rate|gamer",
    "Product specifications": r"specs|specifications|battery|chipset|processor|refresh rate|charging",
    "Camera features": r"camera|photography|portrait mode|night mode|selfie|megapixel",
    "Lifestyle": r"lifestyle|travel|day in the life|outfit|everyday|commute",
    "Memes": r"meme|pov|relatable",
    "Offers and promotions": r"offer|discount|sale|promo|price drop|coupon",
    "Influencer collaborations": r"collab|influencer|creator|ambassador",
    "Educational content": r"tutorial|how to|tips|guide|learn",
    "Community engagement": r"poll|giveaway|community|tell us|ask us",
}
CATEGORIES = (*CATEGORY_RULES, "Other")
PATTERNS = {label: re.compile(rf"\b(?:{pattern})\b", re.I) for label, pattern in CATEGORY_RULES.items()}


def classify(caption):
    if not isinstance(caption, str):
        return "Other"
    return next((label for label, pattern in PATTERNS.items() if pattern.search(caption)), "Other")


def categorized(dataset: Dataset, overrides=None, ai_categories=None):
    frame = dataset.frame.copy()
    if not {"category", "caption"} & set(frame) and not overrides:
        return frame
    supplied = frame.get("category", pd.Series(None, index=frame.index, dtype=object))
    inferred = frame.get("caption", pd.Series(None, index=frame.index, dtype=object)).map(classify)
    frame["category"] = supplied.fillna(inferred)
    frame["category_source"] = "Keyword rule"
    frame.loc[supplied.notna(), "category_source"] = "Source label"
    frame.loc[supplied.isna() & inferred.eq("Other"), "category_source"] = "Unclassified"
    for row, category in (ai_categories or {}).items():
        if row in frame.index and frame.at[row, "category_source"] == "Unclassified":
            frame.at[row, "category"] = category
            frame.at[row, "category_source"] = "Gemini sample"
    for row, category in (overrides or {}).items():
        if row in frame.index and category.strip():
            frame.at[row, "category"] = category.strip()
            frame.at[row, "category_source"] = "Manual edit"
    return frame


def profile(frame, denominator="reach"):
    if "category" not in frame:
        return pd.DataFrame()
    groups = frame.groupby("category", sort=True)
    result = groups.size().rename("Rows").to_frame()
    for field, label in (
        ("interactions", "Engagement"), ("reach", "Reach"), ("shares", "Shares"), ("saves", "Saves"),
    ):
        if field in frame:
            result[f"Median {label.lower()}"] = groups[field].median()
            result[f"{label} rows"] = groups[field].count()
    if denominator in DENOMINATORS and denominator in frame and "interactions" in frame:
        pairs = frame.loc[(frame[denominator] > 0) & frame["interactions"].notna()]
        grouped_pairs = pairs.groupby("category")
        result[f"Rate by {denominator}"] = grouped_pairs["interactions"].sum() / grouped_pairs[denominator].sum()
        result["Rate rows"] = grouped_pairs.size().reindex(result.index, fill_value=0)
    result = result.reset_index(names="Category")
    if "Median engagement" in result:
        valid = result[
            (result["Engagement rows"] >= 5)
            & (result["Engagement rows"] >= result["Rows"] * 0.8)
            & result["Category"].ne("Other")
        ]
        if len(valid) >= 2:
            targets = valid.loc[
                (valid["Rows"] < valid["Rows"].median())
                & (valid["Median engagement"] > valid["Median engagement"].median() * 1.2), "Category"
            ]
            result["Test opportunity"] = result["Category"].isin(targets)
    return result
