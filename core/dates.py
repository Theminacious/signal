"""Parse dates without guessing the order of ambiguous numeric values."""

from dataclasses import dataclass
from datetime import date, datetime
import re
from typing import Literal

import pandas as pd
from openpyxl.utils.datetime import CALENDAR_WINDOWS_1900, from_excel

DateMode = Literal["auto", "day_first", "month_first", "iso", "excel"]
DATE_MODES = {
    "auto": "Automatic · unambiguous only",
    "day_first": "Day first · DD/MM/YYYY",
    "month_first": "Month first · MM/DD/YYYY",
    "iso": "ISO · YYYY-MM-DD / timestamp",
    "excel": "Excel · typed dates or serial numbers",
}
ORDERED = re.compile(r"^(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d{2})(?=$|[ T])")
YEAR_FIRST = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}(?=$|[T\s])|^\d{8}$")
NAMED_MONTH = re.compile(
    r"^(?:\d{1,2}[- .]+[a-z]{3,9}[- ,.]+\d{4}|[a-z]{3,9}[- .]+\d{1,2}[- ,.]+\d{4})(?=$|\s)", re.I
)
CLOCK = re.compile(r"[T\s]\d{1,2}:\d{2}")
SERIAL = re.compile(r"^\d+(?:\.\d+)?$")


@dataclass(frozen=True)
class ParsedDates:
    values: pd.Series
    ambiguous: pd.Series
    timed: pd.Series


def _year(number):
    if len(number) == 4:
        return int(number)
    return 2000 + int(number) if int(number) < 69 else 1900 + int(number)


def _parse_one(value, text, mode, epoch):
    if pd.isna(text):
        return pd.NaT, False, False
    if isinstance(value, (date, datetime)):
        timed = any(getattr(value, attr, 0) for attr in ("hour", "minute", "second", "microsecond"))
        return value, False, timed

    match = ORDERED.match(text)
    if match:
        left, _, right, year = match.groups()
        first, second = int(left), int(right)
        ambiguous = 1 <= first <= 12 and 1 <= second <= 12 and first != second
        if mode in ("iso", "excel") or (mode == "auto" and ambiguous):
            return pd.NaT, ambiguous, False
        day_first = mode == "day_first" or (mode == "auto" and first > 12)
        day, month = (first, second) if day_first else (second, first)
        try:
            normalized = date(_year(year), month, day).isoformat() + text[match.end():]
        except ValueError:
            return pd.NaT, ambiguous, False
        return normalized, ambiguous, bool(CLOCK.search(text))

    if YEAR_FIRST.match(text) or (mode != "iso" and NAMED_MONTH.match(text)):
        return text, False, bool(CLOCK.search(text))
    if mode == "excel" and SERIAL.fullmatch(text):
        serial = float(text)
        # Excel's historic serial 60 describes a nonexistent leap day.
        if 0 <= serial < 2_958_466 and not (epoch == CALENDAR_WINDOWS_1900 and int(serial) == 60):
            try:
                converted = from_excel(serial, epoch=epoch)
            except (OverflowError, ValueError):
                converted = None
            if isinstance(converted, datetime):
                return converted, False, bool(serial % 1)
    return pd.NaT, False, False


def parse_dates(raw, text, mode: DateMode = "auto", *, epoch=None):
    if mode not in DATE_MODES:
        raise ValueError("Choose a supported date interpretation.")
    entries = [_parse_one(value, cleaned, mode, epoch or CALENDAR_WINDOWS_1900)
               for value, cleaned in zip(raw, text)]
    values, ambiguous, timed = zip(*entries) if entries else ((), (), ())
    parsed = pd.Series(pd.to_datetime(list(values), format="mixed", utc=True, errors="coerce"), index=raw.index)
    return ParsedDates(parsed, pd.Series(ambiguous, index=raw.index, dtype=bool),
                       parsed.notna() & pd.Series(timed, index=raw.index, dtype=bool))
