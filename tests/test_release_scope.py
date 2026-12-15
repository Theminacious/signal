"""Release-blocker regression coverage for corrected investigation scope and dates."""

import json
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook
from openpyxl.utils.datetime import CALENDAR_MAC_1904

from core.actions import action_plan
from core.exports import evidence_records
from core.importer import read_file
from core.planner import propose
from core.schema import prepare
from core.scope import InvestigationSpec, ScopeError
from core.workspace import run_audit
from reports.generator import build_report, to_markdown

WINTER_REELS = "Which Instagram Reels in the Winter Drop campaign had the highest reach in the last 7 days?"
ENTITY_QUESTIONS = [
    ("Which campaign had the highest impressions?", "breakdown", ["campaign"], ["impressions"], "total", {},
     "Nova Launch", 519_881),
    ("Which campaign had the highest median impressions?", "breakdown", ["campaign"], ["impressions"], "median", {},
     "Nova Launch", 259_940.5),
    ("Which platform had the highest engagement?", "breakdown", ["platform"], ["interactions"], "total", {},
     "Instagram", 120),
    ("Which content format performed best by reach?", "breakdown", ["format"], ["reach"], "total", {},
     "Video", 800),
    ("Which post had the highest impressions?", "rank", [], ["impressions"], "total", {},
     "Nova strongest", 300_000),
    ("Which Instagram Reels in Nova Launch had the highest reach?", "rank", [], ["reach"], "total",
     {"platform": ["Instagram"], "format": ["Reel"], "campaign": ["Nova Launch"]},
     "Nova second", 200),
]


def _entity_question_rows():
    return [
        {"post_id": "Nova strongest", "campaign": "Nova Launch", "platform": "Instagram", "format": "Reel",
         "impressions": 300_000, "reach": 150, "likes": 20},
        {"post_id": "Nova second", "campaign": "Nova Launch", "platform": "Instagram", "format": "Reel",
         "impressions": 219_881, "reach": 200, "likes": 30},
        {"post_id": "Play first", "campaign": "Play Beyond", "platform": "Facebook", "format": "Carousel",
         "impressions": 200_000, "reach": 600, "likes": 40},
        {"post_id": "Play second", "campaign": "Play Beyond", "platform": "TikTok", "format": "Video",
         "impressions": 261_914, "reach": 300, "likes": 50},
        {"post_id": "Always first", "campaign": "Always On", "platform": "Instagram", "format": "Image",
         "impressions": 100_000, "reach": 400, "likes": 10},
        {"post_id": "Always second", "campaign": "Always On", "platform": "Facebook", "format": "Reel",
         "impressions": 108_923, "reach": 100, "likes": 20},
        {"post_id": "Summer first", "campaign": "Summer Offers", "platform": "Instagram", "format": "Video",
         "impressions": 80_000, "reach": 500, "likes": 60},
        {"post_id": "Summer second", "campaign": "Summer Offers", "platform": "Facebook", "format": "Image",
         "impressions": 78_921, "reach": 100, "likes": 40},
    ]


def test_exact_winter_reels_regression_applies_reach_and_all_filters(make_dataset):
    data = make_dataset([
        {"post_id": "Outside lookback", "date": "2026-11-01", "platform": "ig",
         "format": "Reels", "campaign": "Winter Drop", "reach": 1_000_000, "likes": 10},
        {"post_id": "Higher likes", "date": "2026-11-09", "platform": "Instagram",
         "format": "Reel", "campaign": "Winter Drop", "reach": 100, "likes": 700},
        {"post_id": "Highest reach", "date": "2026-11-09", "platform": "Instagram",
         "format": "Reel", "campaign": "Winter Drop", "reach": 420, "likes": 1},
        {"post_id": "Different campaign", "date": "2026-11-14", "platform": "Instagram",
         "format": "Reel", "campaign": "Evergreen", "reach": 8_000, "likes": 3},
        {"post_id": "Different platform", "date": "2026-11-12", "platform": "Facebook",
         "format": "Reel", "campaign": "Winter Drop", "reach": 7_000, "likes": 10},
        {"post_id": "Different format", "date": "2026-11-11", "platform": "Instagram",
         "format": "Video", "campaign": "Winter Drop", "reach": 6_000, "likes": 11},
        {"post_id": "No reach measured", "date": "2026-11-08", "platform": "Instagram",
         "format": "Reel", "campaign": "Winter Drop", "reach": None, "likes": 500},
    ])
    work = run_audit([data], WINTER_REELS)
    assert work.spec.filters == {"platform": ["Instagram"], "format": ["Reel"], "campaign": ["Winter Drop"]}
    assert work.spec.last_days == 7 and work.spec.metrics == ["reach"]
    assert work.matching_records == 3
    (finding,) = work.investigation.findings
    assert finding.rule == "rank"
    assert finding.evidence.table["Post ID"].tolist() == ["Highest reach", "Higher likes"]
    assert finding.evidence.table["Reach"].tolist() == [420, 100]
    assert evidence_records(work.datasets[0], finding)["_source_row"].tolist() == [3, 4]
    assert finding.evidence.chart == ("Post", "Reach")
    markdown = to_markdown(build_report(work))
    assert "Selected metrics · Reach" in markdown
    assert "Evergreen" not in markdown and "Different platform" not in markdown
    assert any("through latest eligible date 2026-11-14" in value for label, value in work.active_scope if "Date scope" in label)


def test_compare_named_campaigns_by_metric_groups_automatically(make_dataset):
    data = make_dataset([
        {"post_id": 1, "campaign": "Evergreen", "impressions": 500},
        {"post_id": 2, "campaign": "Winter Drop", "impressions": 1200},
        {"post_id": 3, "campaign": "Other", "impressions": 9000},
    ])
    work = run_audit([data], "Compare Evergreen and Winter Drop by impressions.")
    assert work.spec.operations == ["breakdown"]
    assert work.spec.group_by == ["campaign"]
    assert work.spec.filters == {"campaign": ["Evergreen", "Winter Drop"]}
    assert work.matching_records == 2
    assert work.investigation.findings[0].evidence.table["Group"].tolist() == ["Winter Drop", "Evergreen"]


@pytest.mark.parametrize(
    "objective,operation,group_by,metrics,statistic,filters,first_group,first_value",
    ENTITY_QUESTIONS,
)
def test_entity_questions_resolve_grouping_filters_aggregation_and_evidence(
    make_dataset, objective, operation, group_by, metrics, statistic, filters, first_group, first_value,
):
    data = make_dataset(_entity_question_rows())
    work = run_audit([data], objective)

    assert work.spec.operations == [operation]
    assert work.spec.group_by == group_by
    assert work.spec.metrics == metrics
    assert work.spec.statistic == statistic
    assert work.spec.filters == filters
    assert len(work.investigation.findings) == 1
    finding = work.investigation.findings[0]
    table = finding.evidence.table

    assert table.iloc[0]["Group" if operation == "breakdown" else "Post ID"] == first_group
    result_column = statistic.capitalize() if operation == "breakdown" else "Reach" if metrics == ["reach"] else "Impressions"
    assert table.iloc[0][result_column] == pytest.approx(first_value)
    if operation == "breakdown":
        scope = dict(work.active_scope)
        assert scope["Grouping"] == ", ".join({"campaign": "Campaign", "platform": "Platform", "format": "Content format"}[key]
                                               for key in group_by)
        assert scope["Aggregation"].startswith(f"{statistic.capitalize()} ")
        if statistic == "total":
            assert "default when no aggregation is specified" in scope["Aggregation"]
    else:
        assert finding.evidence.chart == ("Post", METRIC_LABELS[metrics[0]])
        assert "Source row" in table
        rows = evidence_records(work.datasets[0], finding)["_source_row"].tolist()
        assert set(rows) == set(table["Source row"])
    report = to_markdown(build_report(work))
    assert "Selected metrics · " in report
    if filters:
        assert "Platform = Instagram" in report and "Campaign = Nova Launch" in report
        assert "Play Beyond" not in report and "Summer Offers" not in report


METRIC_LABELS = {"reach": "Reach", "impressions": "Impressions"}


def test_campaign_total_impressions_match_expected_grouped_results(make_dataset):
    data = make_dataset(_entity_question_rows())
    work = run_audit([data], "Which campaign had the highest impressions?")
    table = work.investigation.findings[0].evidence.table
    totals = {
        "Nova Launch": 519_881,
        "Play Beyond": 461_914,
        "Always On": 208_923,
        "Summer Offers": 158_921,
    }
    assert dict(zip(table["Group"], table["Total"])) == totals
    report = to_markdown(build_report(work))
    for campaign, total in totals.items():
        assert campaign in report and f"{total:,}" in report


def test_confirmed_dates_are_shown_and_unparsed_source_values_are_explicit(make_dataset):
    initial = make_dataset([
        {"post_id": "Ambiguous date", "date": "02/11/2026", "impressions": 100},
        {"post_id": "Unambiguous date", "date": "13/11/2026", "impressions": 80},
        {"post_id": "Invalid date", "date": "31/02/2026", "impressions": 500},
        {"post_id": "No date", "date": None, "impressions": 60},
    ])
    confirmed = prepare(initial.source, date_mode="day_first", confirm_dates=True)
    assert confirmed.frame.loc[2, "date"] == pd.Timestamp("2026-11-02", tz="UTC")
    assert confirmed.frame.loc[3, "date"] == pd.Timestamp("2026-11-13", tz="UTC")

    work = run_audit([confirmed], "Which post had the highest impressions?")
    table = work.investigation.findings[0].evidence.table
    assert table["Post ID"].tolist() == ["Invalid date", "Ambiguous date", "Unambiguous date", "No date"]
    assert table["Date (UTC)"].tolist() == [
        "Unparsed · 31/02/2026", "2026-11-02", "2026-11-13", "Not provided",
    ]
    assert table["Date (UTC)"].notna().all()
    assert set(evidence_records(work.datasets[0], work.investigation.findings[0])["_source_row"]) == {2, 3, 4, 5}


def test_date_interpretation_propagates_to_periods_findings_and_reports(make_dataset):
    # Mix unambiguous day-first dates (11/11, 13..14 Nov) with 11 ambiguous 01/11..10/11, 12/11 dates.
    rows = []
    for day in range(1, 15):
        likes = 100 if day <= 7 else 40
        rows.append({"post_id": f"p{day}", "date": f"{day:02}/11/2026", "likes": likes})
    initial = make_dataset(rows)
    assert initial.dates_need_confirmation
    assert len(initial.ambiguous_rows) == 11
    # Before confirmation, ambiguous rows are masked to NaT and only 11/11, 13/11 and 14/11 remain dated.
    assert initial.frame["date"].notna().sum() == 3

    day_first = prepare(initial.source, date_mode="day_first", confirm_dates=True)
    work_df = run_audit([day_first], "Compare likes across 7-day windows.", days=7)
    assert work_df.periods[day_first.id]["Period"].tolist() == ["2026-11-01 to 2026-11-07", "2026-11-08 to 2026-11-14"]
    rules_df = {f.rule: f for f in work_df.investigation.findings}
    assert "compare" in rules_df
    assert rules_df["compare"].evidence.table["Median"].tolist() == [100.0, 40.0]
    assert "2026-11-01 to 2026-11-07 vs 2026-11-08 to 2026-11-14" in to_markdown(build_report(work_df))

    month_first = prepare(initial.source, date_mode="month_first", confirm_dates=True)
    work_mf = run_audit([month_first], "Compare likes across 7-day windows.", days=7)
    # In month_first, 01/11..12/11 become Jan..Dec 11, so consecutive 7-day windows at the end (Nov 13-14) lack 5+ posts in prior 7 days.
    assert not work_mf.periods
    assert not work_mf.investigation.findings


def test_explicit_brand_category_date_range_and_ascending_limit(make_dataset):
    base = dict(brand="Aster Mobile", category="Gaming", platform="Instagram", format="Video")
    data = make_dataset([
        {**base, "post_id": "a", "date": "2026-11-03", "impressions": 9},
        {**base, "post_id": "b", "date": "2026-11-05", "impressions": 2},
        {**base, "post_id": "c", "date": "2026-11-05", "impressions": 3},
        {**base, "post_id": "d", "date": "2026-10-05", "impressions": 0},
        {**base, "post_id": "e", "date": "2026-11-05", "brand": "Kite", "impressions": 0},
        {**base, "post_id": "f", "date": "2026-11-05", "category": "Lifestyle", "impressions": 1},
    ])
    result = run_audit([data], "Rank the bottom 2 Aster Mobile Gaming videos by impressions from 2026-11-03 to 2026-11-05.")
    assert result.spec.direction == "ascending" and result.spec.limit == 2
    assert result.spec.date_start == date(2026, 11, 3)
    assert result.spec.filters == {"brand": ["Aster Mobile"], "category": ["Gaming"], "format": ["Video"]}
    assert result.matching_records == 3
    assert result.investigation.findings[0].evidence.table["Post ID"].tolist() == ["b", "c"]


def test_requested_missing_metric_never_falls_back(make_dataset):
    data = make_dataset([{"platform": "Instagram", "format": "Reel", "campaign": "Winter Drop",
                          "date": "2026-11-03", "likes": 99}])
    work = run_audit([data], WINTER_REELS)
    assert work.spec.metrics == ["reach"]
    assert not work.investigation.findings
    assert "Reach is unavailable" in work.investigation.steps[0].detail
    assert "Selected metrics · Reach" in to_markdown(build_report(work))


def test_unknown_named_filter_cannot_broaden_scope(make_dataset):
    data = make_dataset([{"campaign": "Winter Drop", "reach": 99}])
    work = run_audit([data], "Rank top 5 posts in the Phantom campaign by reach.")
    assert work.spec.filters == {"campaign": ["Phantom"]}
    assert work.scope_issues and "did not match" in work.scope_issues[0]
    assert not work.investigation.findings
    manual = InvestigationSpec(operations=["rank"], metrics=["reach"], filters={"campaign": ["Winter Drop"]})
    assert run_audit([data], work.investigation.objective, spec=manual).matching_records == 1


def test_groups_and_multiple_metrics_use_requested_source_rows(make_dataset):
    data = make_dataset([
        {"post_id": 1, "platform": "Instagram", "format": "Reel", "likes": 10, "reach": 20, "views": 8500},
        {"post_id": 2, "platform": "Instagram", "format": "Reel", "likes": 15, "reach": 30, "views": 100},
        {"post_id": 3, "platform": "Instagram", "format": "Image", "likes": 40, "reach": 90, "views": 50},
        {"post_id": 4, "platform": "Facebook", "format": "Reel", "likes": 95, "reach": 3000, "views": 1000},
    ])
    spec = InvestigationSpec(operations=["breakdown"], filters={"platform": ["Instagram"]},
                             metrics=["likes", "reach"], group_by=["format"], limit=1, statistic="total")
    work = run_audit([data], "Compare groups", spec=spec)
    assert work.matching_records == 3
    assert len({finding.id for finding in work.investigation.findings}) == 2
    outcomes = {finding.metric: finding.evidence.table.iloc[0].to_dict() for finding in work.investigation.findings}
    assert {key: result["Total"] for key, result in outcomes.items()} == {"likes": 40, "reach": 90}
    assert all(result["Group"] == "Image" for result in outcomes.values())
    markdown = to_markdown(build_report(work))
    assert "Selected metrics · Likes, Reach" in markdown
    assert "| Views |" not in markdown


def test_two_explicit_periods_and_groupings_exclude_gap_records(make_dataset):
    start = date(2026, 11, 1)
    data = make_dataset([{"post_id": i, "date": start + timedelta(days=i % 21), "platform": "Instagram",
                          "campaign": "Winter Drop" if i < 21 else "Evergreen", "reach": i + 1}
                         for i in range(42)])
    work = run_audit(
        [data],
        "Compare reach by campaign from 2026-11-01 to 2026-11-07 and 2026-11-15 to 2026-11-21.",
    )
    assert work.spec.operations == ["compare"] and work.spec.group_by == ["campaign"]
    assert work.matching_records == 28
    (finding,) = work.investigation.findings
    assert finding.evidence.table["Group"].tolist() == ["All matching records"] * 2 + ["Evergreen"] * 2 + ["Winter Drop"] * 2
    assert all("2026-11-08" not in key for key in finding.evidence.groups)


def test_compound_request_keeps_both_supported_operations():
    plan, _, issues = propose("Compare competitor campaigns and summarize audience feedback separately.")
    assert plan.operations == ["competitor", "audience"] and issues == []


@pytest.mark.parametrize("objective", [
    "Rank the top Instagram posts by reach in the region North.",
    "Rank the top posts by follower-normalized reach.",
    "Rank the top and bottom posts by reach.",
    "Group by author and rank the posts by reach.",
])
def test_unsupported_scope_constraints_are_reported(objective):
    _, _, issues = propose(objective)
    assert issues


def test_gemini_schema_cannot_drop_reviewed_constraints():
    fake = lambda *_: json.dumps({"operations": ["campaign"], "metrics": ["interactions"],
                                  "direction": "ascending", "filters": {"brand": ["Invented Brand"]}})
    plan, planner, issues = propose(WINTER_REELS, {"campaign": ["Winter Drop"], "platform": ["Instagram"],
                                                   "format": ["Reel"], "brand": ["Aster Mobile"]}, fake)
    assert planner == "Gemini plan" and plan.operations == ["rank"]
    assert plan.metrics == ["reach"] and plan.direction == "descending"
    assert plan.filters["campaign"] == ["Winter Drop"] and plan.last_days == 7
    assert issues and any("Invented Brand" in issue for issue in issues)


def test_day_month_confirmation_and_invalid_mixes(make_dataset):
    initial = make_dataset([
        {"date": "02/11/2026", "likes": 1}, {"date": "13/11/2026", "likes": 2},
        {"date": "11/13/2026", "likes": 3}, {"date": "2026-11-04T09:00:00+05:30", "likes": 4},
        {"date": "31/02/2026", "likes": 5}, {"date": "later", "likes": 6}, {"date": "07/07/2026", "likes": 7},
    ])
    observed = initial.frame["date"].dt.strftime("%Y-%m-%d").fillna("missing").tolist()
    assert observed == ["missing", "2026-11-13", "2026-11-13", "2026-11-04", "missing", "missing", "2026-07-07"]
    assert initial.ambiguous_rows == (2,)
    tentative = prepare(initial.source, date_mode="day_first")
    assert pd.isna(tentative.frame.at[2, "date"]) and tentative.dates_need_confirmation
    with pytest.raises(ScopeError, match="Confirm the date interpretation"):
        run_audit([tentative], "Rank posts by likes")
    indian = prepare(initial.source, date_mode="day_first", confirm_dates=True)
    us = prepare(initial.source, date_mode="month_first", confirm_dates=True)
    assert indian.frame.at[2, "date"] == pd.Timestamp("2026-11-02", tz="UTC")
    assert us.frame.at[2, "date"] == pd.Timestamp("2026-02-11", tz="UTC")
    assert pd.isna(indian.frame.at[4, "date"]) and pd.isna(us.frame.at[3, "date"])
    assert not indian.dates_need_confirmation
    assert run_audit([indian], "Rank posts by likes").matching_records == 7


def test_native_and_serial_excel_dates_use_workbook_epoch():
    sheet_book = Workbook()
    sheet_book.epoch = CALENDAR_MAC_1904
    sheet_book.active.append(["date", "likes"])
    sheet_book.active.append([datetime(2026, 1, 2, 17, 5), 7])
    sheet_book.active.append([1.5, 2])
    output = BytesIO()
    sheet_book.save(output)
    (source,) = read_file("dates.xlsx", output.getvalue())
    automatic = prepare(source)
    explicit = prepare(source, date_mode="excel")
    assert automatic.frame.at[2, "date"] == pd.Timestamp("2026-01-02T17:05:00Z")
    assert pd.isna(automatic.frame.at[3, "date"])
    assert explicit.frame.at[3, "date"] == pd.Timestamp("1904-01-02T12:00:00Z")
    assert explicit.frame["has_time"].all()


def test_action_plan_detects_mix_shift_without_attributing_it_to_format(make_dataset):
    rows = []
    for day in range(14):
        for platform, format_, count, likes in (
            ("Instagram", "Reel", 9 if day < 7 else 8, 200),
            ("Facebook", "Image", 1 if day < 7 else 12, 45),
        ):
            rows.extend({"post_id": f"{day}-{platform}-{i}", "date": date(2026, 11, 1) + timedelta(days=day),
                         "likes": likes, "platform": platform, "format": format_} for i in range(count))
    work = run_audit([make_dataset(rows)], "Audit aggregate efficiency and content formats in 7-day windows.")
    by_rule = {finding.rule: finding for finding in work.investigation.findings}
    diagnostic = by_rule["aggregate"].evidence.diagnostic
    assert diagnostic["Within-platform contribution"].sum() == 0
    assert diagnostic["Mix contribution"].sum() == pytest.approx(-77.5)
    assert "no shared platform" in by_rule["format"].title
    assert "platform allocation" in action_plan(work)[0].finding.recommendation.action


def test_public_demo_mode_hides_uploads_and_provider(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SIGNAL_PUBLIC_DEMO", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-never-transmitted")
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run()
    assert not app.exception
    assert not any(button.label == "Import your data" for button in app.button)
    next(button for button in app.button if button.label == "Try a sample audit").click().run()
    assert len(app.session_state["work"].investigation.findings) == 17
    app.radio(key="page").set_value("New Investigation").run()
    assert not any(option.label == "Use Gemini for this investigation" for option in app.checkbox)
    app.radio(key="page").set_value("Data Workspace").run()
    assert not app.get("file_uploader")


def test_ambiguous_dates_can_be_confirmed_directly_from_ask_signal(make_dataset):
    from streamlit.testing.v1 import AppTest

    data = make_dataset([
        {"post_id": "a", "date": "02/11/2026", "likes": 1},
        {"post_id": "b", "date": "13/11/2026", "likes": 2},
    ])
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=15).run()
    app.session_state["datasets"] = [data]
    app.session_state["origin"] = "upload"
    app.radio(key="page").set_value("New Investigation").run()
    assert not app.exception
    assert any("SIGNAL will not guess their order" in item.value for item in app.warning)

    app.selectbox(key=f"ask-date-mode-{data.id}-0").set_value("day_first").run()
    app.checkbox(key=f"ask-confirm-dates-{data.id}-0-day_first").check().run()
    app.button(key=f"ask-save-dates-{data.id}").click().run()

    updated = app.session_state["datasets"][0]
    assert not app.exception
    assert not updated.dates_need_confirmation
    assert updated.frame.loc[2, "date"] == pd.Timestamp("2026-11-02", tz="UTC")


def test_hosted_entrypoint_forces_public_demo_and_strips_keys(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.delenv("SIGNAL_PUBLIC_DEMO", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "fake-never-transmitted")
    monkeypatch.setenv("GOOGLE_API_KEY", "fake-never-transmitted")
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py").run()
    assert not app.exception
    assert not any(button.label == "Import your data" for button in app.button)
    app.selectbox(key="workspace_mode").set_value("CSV/Excel Audit").run()
    next(button for button in app.button if button.label == "Try a sample audit").click().run()
    assert len(app.session_state["work"].investigation.findings) == 17
    app.radio(key="page").set_value("New Investigation").run()
    assert not any(option.label == "Use Gemini for this investigation" for option in app.checkbox)
    app.radio(key="page").set_value("Data Workspace").run()
    assert not app.get("file_uploader")


def test_simplified_ux_navigation_and_example_questions():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=15).run()
    assert not app.exception
    next(button for button in app.button if button.label == "Try a sample audit").click().run()
    assert not app.exception
    for page_key in (
        "Overview", "New Investigation", "Audit Findings", "Content DNA",
        "Competitor Intelligence", "Audience Intelligence", "Reports", "Data Workspace", "Settings",
    ):
        app.radio(key="page").set_value(page_key).run()
        assert not app.exception, page_key
    app.radio(key="page").set_value("New Investigation").run()
    next(button for button in app.button if button.label == "Check whether growth is healthy").click().run()
    assert not app.exception
    assert app.session_state["ask_objective_text"] == "Check whether growth is healthy"


def test_competitor_summary_withholds_single_account_metric():
    import pandas as pd
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=15).run()
    next(button for button in app.button if button.label == "Try a sample audit").click().run()
    competitor = next(data for data in app.session_state["datasets"] if data.kind == "Competitor performance")
    for field in ("likes", "comments", "shares", "saves", "interactions"):
        if field in competitor.frame:
            competitor.frame[field] = pd.NA
    app.radio(key="page").set_value("Competitor Intelligence").run()
    assert not app.exception
    assert any("Engagement comparison" in item.value and "Withheld" in item.value for item in app.html)


def test_stale_findings_cleared_when_scope_becomes_unsupported(make_dataset):
    from streamlit.testing.v1 import AppTest

    data = make_dataset([
        {"post_id": i, "date": f"2026-11-{i + 1:02}", "platform": "Instagram", "format": "Reel",
         "campaign": "Winter Drop", "reach": 100 * (i + 1)}
        for i in range(10)
    ])
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=15).run()
    app.session_state["datasets"] = [data]
    app.session_state["origin"] = "upload"
    app.session_state["work"] = run_audit([data], WINTER_REELS)
    assert len(app.session_state["work"].investigation.findings) == 1

    # Unsupported request must not leave prior findings behind when audited.
    work_bad = run_audit([data], "Forecast sales from campaign reach for the next quarter.")
    assert not work_bad.investigation.findings
    assert work_bad.note is not None
