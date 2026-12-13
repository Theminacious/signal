from datetime import datetime
from io import BytesIO

import pandas as pd
import pytest
from openpyxl import Workbook

from core.exports import csv_bytes
from core.importer import MAX_FILE_BYTES, ImportProblem, read_batch, read_file
from core.schema import detect_mapping, parse_numeric, prepare


def test_csv_multiline_source_rows_and_aliases():
    data = b' PUBLISHED AT ,Total Likes,Caption,Views\n2025-05-01,120,"multi\nline",600\n2025-05-02,150,third,900\n'
    (source,) = read_file("test.csv", data)
    assert source.raw.index.tolist() == [2, 4]
    assert source.raw.at[2, "Caption"] == "multi\nline"
    dataset = prepare(source)
    assert dataset.mapping == {"date": "PUBLISHED AT", "caption": "Caption", "likes": "Total Likes", "views": "Views"}
    assert "impressions" not in dataset.frame
    assert dataset.frame.at[2, "interactions"] == 120


def test_xlsx_distinct_sheets_physical_rows_and_dates():
    book = Workbook()
    sheet = book.active
    sheet.title = "Posts"
    sheet.append(["Date", "Reactions"])
    sheet.append([datetime(2025, 5, 2), 12])
    sheet.append([None, None])
    sheet.append([datetime(2025, 5, 6, 19, 20), 14])
    comments = book.create_sheet("Comments")
    comments.append(["Comment"])
    comments.append(["Where can I buy it?"])
    stream = BytesIO()
    book.save(stream)
    source, audience = read_file("workbook.xlsx", stream.getvalue())
    assert source.name == "workbook.xlsx / Posts"
    assert source.raw.index.tolist() == [2, 4]
    posts = prepare(source)
    assert posts.frame.at[2, "date"] == pd.Timestamp("2025-05-02", tz="UTC")
    assert not posts.frame.at[2, "has_time"]
    assert posts.frame.at[4, "has_time"]
    assert prepare(audience).kind == "Audience comments"


@pytest.mark.parametrize(("raw", "expected"), [
    (" 1,234 ", 1234), ("2.5 K", 2500), ("1.2m", 1_200_000), ("3B", 3_000_000_000), (0, 0),
])
def test_numeric_normalization(raw, expected):
    assert parse_numeric(raw) == expected


@pytest.mark.parametrize("missing", [None, pd.NA, "", "unknown", "NaN", "10%", "12,00", "inf"])
def test_reject_unavailable_or_invalid_count_values(missing):
    assert pd.isna(parse_numeric(missing))


def test_numeric_percentage_conventions_are_explicit():
    assert parse_numeric("7.5%", percentage=True) == .075
    assert parse_numeric("7.5", percentage=True, bare_percent=True) == .075
    assert parse_numeric("0.075", percentage=True) == .075


def test_detect_manual_mapping_and_missing_metrics():
    (source,) = read_file("odd.csv", b'Post,Applause,Replies\n1,18,2\n2,-5,3\n3,12,\n')
    assert detect_mapping(source.raw.columns) == {"comments": "Replies"}
    dataset = prepare(source, {"post_id": "Post", "likes": "Applause", "comments": "Replies"})
    assert dataset.frame["interactions"].tolist()[0] == 20
    assert dataset.frame["interactions"].isna().sum() == 2
    assert {issue.name for issue in dataset.issues} >= {"Invalid or negative metrics", "Missing values"}
    with pytest.raises(ValueError, match="at most one"):
        prepare(source, {"likes": "Applause", "comments": "Applause"})


def test_reported_and_component_engagement_remain_distinct(make_dataset):
    data = make_dataset([
        {"post_id": 1, "likes": 50, "comments": 10, "engagement": 65},
        {"post_id": 2, "likes": 50, "comments": 10, "engagement": None},
    ])
    assert data.components == ("engagement",)
    assert data.frame.at[2, "interactions"] == 65
    assert pd.isna(data.frame.at[3, "interactions"])


def test_duplicate_source_rows_and_conflicting_scoped_ids(make_dataset):
    data = make_dataset([
        {"post_id": 1, "platform": "ig", "likes": 10},
        {"post_id": 1, "platform": "ig", "likes": 10},
        {"post_id": 1, "platform": "Instagram", "likes": 11},
        {"post_id": 1, "platform": "Facebook", "likes": 12},
        {"post_id": 2, "platform": "IG", "likes": 20},
    ])
    assert data.frame.index.tolist() == [5, 6]
    assert data.source.raw.index.tolist() == [2, 3, 4, 5, 6]
    assert {issue.name for issue in data.issues} >= {
        "Exact duplicate rows", "Conflicting post IDs", "Platform aliases normalized",
    }


def test_mixed_dates_timezone_and_invalid_dates(make_dataset):
    data = make_dataset([
        {"date": "2025-05-01T03:00:00+05:30", "likes": 1},
        {"date": "05/02/2025", "likes": 2},
        {"date": "3 May 2025", "likes": 3},
        {"date": "2025", "likes": 4},
        {"date": "09:15", "likes": 5},
        {"date": "not a date", "likes": 6},
    ])
    assert data.frame["date"].iloc[0] == pd.Timestamp("2025-04-30T21:30:00Z")
    assert pd.isna(data.frame["date"].iloc[1])
    assert data.frame["date"].iloc[2] == pd.Timestamp("2025-05-03T00:00:00Z")
    assert data.frame["date"].isna().sum() == 4
    assert data.dates_need_confirmation
    us = prepare(data.source, date_mode="month_first", confirm_dates=True)
    assert us.frame["date"].iloc[1] == pd.Timestamp("2025-05-02T00:00:00Z")
    assert us.frame["date"].isna().sum() == 3
    assert data.frame["has_time"].tolist() == [True, False, False, False, False, False]


def test_empty_unsupported_invalid_and_oversized_inputs():
    assert prepare(read_file("empty.csv", b"")[0]).frame.empty
    unsupported = prepare(read_file("unknown.csv", b"Something,Else\n1,2\n")[0])
    assert unsupported.kind == "General marketing data"
    assert any(issue.name == "Unrecognized schema" for issue in unsupported.issues)
    with pytest.raises(ImportProblem, match="CSV or XLSX"):
        read_file("script.txt", b"data")
    with pytest.raises(ImportProblem, match="smaller"):
        read_file("report.csv", b"x" * (MAX_FILE_BYTES + 1))
    loaded, errors = read_batch([
        ("malformed.xlsx", b"not an excel file"), ("valid.csv", b"likes\n10\n"), ("valid.csv", b"likes\n10\n"),
    ])
    assert len(loaded) == len(errors) == 1
    assert "malformed.xlsx" in errors[0]


def test_csv_export_escapes_formulas_in_values_and_headers():
    frame = pd.DataFrame({"=Danger": ["  =1+2", "@handle", "\ttext", "-12", "ordinary", -7]})
    rendered = csv_bytes(frame).decode("utf-8-sig")
    assert rendered.splitlines() == ["'=Danger", "'  =1+2", "'@handle", "'\ttext", "'-12", "ordinary", "-7"]
