"""Select a deterministic analysis. Retrieved content never enters the AI prompt."""

import re

from pydantic import BaseModel
from typing import Literal


class Route(BaseModel):
    intent: Literal["comments", "posts", "formats", "themes", "frequency", "briefing", "products", "strategies", "campaigns", "opportunities", "ideas", "history", "typical", "unsupported"]


def route(question, request=None):
    if re.search(r"(?:SIGNAL_META_ACCESS_TOKEN|GEMINI_API_KEY|GOOGLE_API_KEY)\s*[:=]|"
                 r"\b(?:EA[A-Za-z0-9]{45,}|AIza[A-Za-z0-9_-]{30,})\b", question, re.I):
        return "unsupported"
    if re.search(r"\b(reach|impressions|views|demographics|saves|shares|organic|sentiment|revenue|conversions)\b", question, re.I):
        return "unsupported"
    for pattern, intent in (
        (r"changed|previous|since last", "history"),
        (r"generat.*idea|campaign idea|opening hook", "ideas"),
        (r"missing|content gap|opportunit|experiment|test next", "opportunities"),
        (r"typical|median", "typical"),
        (r"strateg|doing differently|positioning", "strategies"),
        (r"\bcampaigns?\b", "campaigns"),
        (r"products?|features?|promoting", "products"),
        (r"\bcomments\b", "comments"),
        (r"frequen|publishes most|posts most", "frequency"),
        (r"\bformats?\b", "formats"),
        (r"campaign|theme|promot|product|focus", "themes"),
        (r"opportunit|experiment|brief|tell.*marketing team", "briefing"),
        (r"compar|perform|work|top|best", "posts"),
    ):
        if re.search(pattern, question, re.I):
            return intent
    if request:
        try:
            response = request(
                "Route the user question to one supported analysis. Return only the intent. "
                "Choose unsupported for private metrics, time filters or requests outside the schema.",
                {"question": question[:300]}, Route,
            )
            return Route.model_validate_json(response).intent
        except (RuntimeError, ValueError, TypeError):
            pass
    return "unsupported"
