import pandas as pd
import pytest

from core.content import categorized, profile
from core.exports import evidence_records
from core.investigator import OPERATIONS, Options, investigate
from core.metrics import change, engagement_rate, period_windows


def matching_periods(prior, current):
    items = []
    start = pd.Timestamp("2025-05-01")
    for period, generator in enumerate((prior, current)):
        for day in range(7):
            for values in generator(day):
                items.append({"post_id": len(items) + 1, "date": (start + pd.Timedelta(days=day + 7 * period)).isoformat(),
                              **values})
    return items


def test_engagement_and_documented_denominators_exclude_missing_and_zero(make_dataset):
    data = make_dataset([
        {"post_id": 1, "likes": 8, "comments": 2, "reach": 20, "impressions": 25, "followers": 100},
        {"post_id": 2, "likes": 18, "comments": 2, "reach": 80, "impressions": 175, "followers": 300},
        {"post_id": 3, "likes": 15, "comments": None, "reach": 60, "impressions": 120, "followers": 50},
        {"post_id": 4, "likes": 6, "comments": 3, "reach": 0, "impressions": 0, "followers": 0},
    ])
    assert data.frame["interactions"].sum() == 39
    assert engagement_rate(data.frame, "reach") == (.30, 2)
    assert engagement_rate(data.frame, "impressions") == (.15, 2)
    assert engagement_rate(data.frame, "followers") == (.075, 2)
    assert engagement_rate(data.frame.iloc[-1:], "reach") == (None, 0)
    assert change(0, 12) is None
    with pytest.raises(ValueError):
        engagement_rate(data.frame, "views")


def test_period_boundaries_comparable_and_calendar_months(make_dataset):
    data = make_dataset(matching_periods(lambda _: [{"likes": 100}], lambda _: [{"likes": 70}]))
    windows = period_windows(data.frame, 7)
    assert len(windows.previous) == len(windows.current) == 7
    assert windows.previous_label == "2025-05-01 to 2025-05-07"
    assert windows.current_label == "2025-05-08 to 2025-05-14"
    assert period_windows(data.frame, 8) is None
    dates = ["2025-01-01", "2025-02-01", "2025-03-01", "2025-04-02"]
    monthly = make_dataset([{"date": date, "likes": n} for n, date in enumerate(dates)])
    windows = period_windows(monthly.frame, calendar_months=True)
    assert windows.previous_label == "2025-02-01 to 2025-02-28"
    assert windows.current_label == "2025-03-01 to 2025-03-31"
    assert (windows.previous_days, windows.current_days) == (28, 31)


def test_misleading_aggregate_growth_exact_calculations_and_provenance(make_dataset):
    data = make_dataset(matching_periods(lambda _: [{"likes": 100}], lambda _: [{"likes": 75}, {"likes": 75}]))
    result = OPERATIONS["aggregate"](data, data.frame, Options(days=7))
    assert result.finding
    assert "rose 50.0%" in result.finding.observation
    assert "fell 25.0%" in result.finding.observation
    assert "rose 100.0%" in result.finding.observation
    table = result.finding.evidence.table
    assert table["Total"].tolist() == [700, 1050]
    assert table["Published"].tolist() == [7, 14]
    records = evidence_records(data, result.finding)
    assert records["_source_row"].tolist() == list(range(2, 23))
    assert records["likes"].sum() == 1750
    assert result.finding.sample_size == len(records)
    assert result.finding.evidence.id == "E-aggregate-fixture"
    assert any("Partial engagement definition" in item for item in result.finding.limitations)


def test_aggregate_rejects_low_window_metric_coverage(make_dataset):
    data = make_dataset(matching_periods(lambda _: [{"likes": 100}],
                                         lambda _: [{"likes": 80}, {"likes": 80}, {"likes": None}, {"likes": None}]))
    result = OPERATIONS["aggregate"](data, data.frame, Options(days=7))
    assert result.unavailable
    assert result.finding is None


@pytest.mark.parametrize(("rule", "field"), [("format", "format"), ("campaign", "campaign"), ("platform", "platform")])
def test_group_comparisons_and_minimum_sample(make_dataset, rule, field):
    data = make_dataset([{"post_id": index, field: label, "likes": value}
                         for index, (label, value) in enumerate([("A", 100)] * 5 + [("B", 40)] * 5 + [("C", 200)] * 4)])
    result = OPERATIONS[rule](data, data.frame, Options(platform_compatible=True))
    table = result.finding.evidence.table
    assert table["Group"].tolist() == ["A", "B"]
    assert table["Rows"].tolist() == [5, 5]
    assert table["Median"].tolist() == [100, 40]
    if rule == "platform":
        assert OPERATIONS[rule](data, data.frame, Options()).unavailable


def test_standout_uses_leave_one_out_comparable_peers(make_dataset):
    values = [10, 10, 12, 12, 13, 40]
    data = make_dataset([{"post_id": index, "platform": "Instagram", "format": "Reel", "likes": value}
                         for index, value in enumerate(values)])
    table = OPERATIONS["standouts"](data, data.frame, Options()).finding.evidence.table
    assert table["Source row"].tolist() == [7]
    assert table["Peer rows"].tolist() == [5]
    assert table["Peer median"].tolist() == [12]
    assert table.at[0, "Multiple"] == pytest.approx(40 / 12)


def test_robust_anomaly_with_exact_fences(make_dataset):
    data = make_dataset([{"post_id": i, "engagement": value} for i, value in enumerate([*range(1, 13), 500])])
    result = OPERATIONS["anomaly"](data, data.frame, Options())
    assert result.finding.evidence.table.iloc[0].to_dict() == {
        "Source row": 14, "Value": 500., "Direction": "High",
        "Q1": 4., "Q3": 10., "Lower fence": -14., "Upper fence": 28.,
    }


def test_anomaly_skips_small_samples_and_handles_zero_variance(make_dataset):
    short = make_dataset([{"post_id": i, "likes": i} for i in range(6)])
    assert OPERATIONS["anomaly"](short, short.frame, Options()).unavailable
    constant = make_dataset([{"post_id": i, "likes": 1} for i in range(14)])
    result = OPERATIONS["anomaly"](constant, constant.frame, Options())
    assert result.finding is None
    assert "Interquartile range is zero" in result.detail


def test_concentration_ceiling_and_total(make_dataset):
    data = make_dataset([{"post_id": i, "likes": value} for i, value in enumerate([100, 100] + [10] * 18)])
    finding = OPERATIONS["concentration"](data, data.frame, Options()).finding
    assert finding.severity == "High"
    assert finding.evidence.table["Rows"].tolist() == [2, 18]
    assert finding.evidence.table["Engagement share"].tolist()[0] == pytest.approx(200 / 380)


def test_publishing_association_uses_utc_weekday(make_dataset):
    start = pd.Timestamp("2025-05-05")
    rows = []
    for day in range(14):
        for post in range(4):
            rows.append({"post_id": len(rows) + 1, "date": (start + pd.Timedelta(days=day)).date().isoformat(),
                         "likes": 100 if day % 7 == 0 else 40 + post})
    data = make_dataset(rows)
    finding = OPERATIONS["publishing"](data, data.frame, Options()).finding
    table = finding.evidence.table
    assert table.at[0, "Dimension"] == "weekday"
    assert table.at[0, "Group"] == "Monday"
    assert table.at[0, "Rows"] == 8
    assert "associated" in finding.title


def test_composition_change_in_percentage_points(make_dataset):
    data = make_dataset(matching_periods(lambda _: [{"likes": 70, "comments": 30}],
                                         lambda _: [{"likes": 90, "comments": 10}]))
    finding = OPERATIONS["composition"](data, data.frame, Options(days=7)).finding
    assert "20.0 percentage-point" in finding.observation
    assert finding.evidence.table["Share"].tolist() == [.7, .3, .9, .1]


def test_deterioration_keeps_supporting_segments(make_dataset):
    data = make_dataset(matching_periods(lambda _: [{"likes": 100, "campaign": "A"}, {"likes": 70, "campaign": "B"}],
                                         lambda _: [{"likes": 50, "campaign": "A"}, {"likes": 65, "campaign": "B"}]))
    finding = OPERATIONS["deterioration"](data, data.frame, Options(days=7)).finding
    assert "32.4%" in finding.observation
    assert "Within A" in finding.observation
    assert finding.evidence.table["Segment"].unique().tolist() == ["All measured posts", "A", "B"]
    assert finding.sample_size == 28


def test_category_source_precedence_manual_edits_and_comparison(make_dataset):
    rows = [{"post_id": i, "likes": 100 if i < 6 else 20, "reach": 200,
             "caption": "Smooth gaming test" if i < 6 else "Huge sale today"}
            for i in range(14)]
    rows[0]["category"] = "Provided"
    data = make_dataset(rows)
    frame = categorized(data, {2: "Gaming"})
    assert frame.at[2, "category_source"] == "Manual edit"
    assert frame.at[3, "category_source"] == "Keyword rule"
    assert categorized(data).at[2, "category"] == "Provided"
    finding = OPERATIONS["category"](data, frame, Options()).finding
    assert finding.evidence.table["Group"].tolist() == ["Gaming", "Offers and promotions"]
    summary = profile(frame).set_index("Category")
    assert bool(summary.at["Gaming", "Test opportunity"])
    assert summary.at["Gaming", "Rate by reach"] == .5


def test_campaign_rollups_are_not_treated_as_posts(make_dataset):
    data = make_dataset([{"campaign": "A", "likes": 100}], kind="Campaign performance")
    work = investigate([data], ["campaign"], "Review campaigns", "Local plan")
    assert work.findings == []
    assert work.steps[0].status == "Unavailable"
    assert "distinct post IDs" in work.steps[0].detail
