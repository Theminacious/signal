"""Deterministic investigations. Every emitted result includes reproducible evidence."""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from core.content import categorized
from core.metrics import adequate, change, compare_groups, metric_values, period_windows
from core.models import Dataset, Evidence, Finding, Investigation, Recommendation, Step
from core.schema import text_value
from core.scope import DIMENSIONS, METRICS, SCOPED_OPERATIONS, InvestigationSpec

RULES = {
    "aggregate": "Aggregate growth vs. efficiency",
    "format": "Content format effectiveness",
    "standouts": "Hidden high-performing content",
    "campaign": "Campaign performance",
    "anomaly": "Performance anomalies",
    "concentration": "Content concentration risk",
    "publishing": "Publishing patterns",
    "composition": "Engagement composition",
    "deterioration": "Period deterioration",
    "platform": "Cross-platform efficiency",
    "category": "Content category effectiveness",
}

SEVERITY = {"Critical": 0, "High": 1, "Medium": 2, "Informational": 3}
OPERATION_LABELS = RULES | SCOPED_OPERATIONS


@dataclass(frozen=True)
class Thresholds:
    group_minimum: int = 5
    robust_minimum: int = 12
    completeness: float = 0.8
    meaningful_change: float = 0.15
    strong_change: float = 0.30
    mix_shift: float = 0.08
    concentration: float = 0.35
    dates_coverage: float = 0.8
    minimum_period_posts: int = 5


@dataclass(frozen=True)
class Options:
    days: int = 30
    calendar_months: bool = False
    platform_compatible: bool = False
    thresholds: Thresholds = Thresholds()
    scope: InvestigationSpec | None = None


@dataclass(frozen=True)
class Result:
    finding: Finding | None
    detail: str
    unavailable: bool = False


def unavailable(detail):
    return Result(None, detail, True)


def checked(detail):
    return Result(None, detail)


def _rows(frame):
    return tuple(map(int, frame.index))


def _number(value):
    return f"{value:,.1f}".removesuffix(".0")


def _percentage(value):
    return f"{value:.1%}"


def _metric_name(metric):
    return METRICS.get(metric, metric.title()).lower()


def _selected_metrics(options, candidates):
    if options.scope and options.scope.metrics:
        return tuple(metric for metric in options.scope.metrics if metric in candidates)
    return candidates


def _metric(frame, options, candidates=("interactions", "reach", "impressions", "views"), minimum=None):
    thresholds = options.thresholds
    if options.scope and options.scope.metrics and set(candidates) == {"interactions", "reach", "impressions", "views"}:
        candidates = tuple(METRICS)
    for field in _selected_metrics(options, candidates):
        if adequate(frame, field, minimum=minimum or thresholds.group_minimum,
                    completeness=thresholds.completeness):
            return field
    return None


def recommend(action, objective, experiment, metric, evaluation="Two comparable publishing weeks",
              risk="Account for format, platform, paid support, and campaign mix when evaluating the result."):
    return Recommendation(action, objective, experiment, metric, evaluation, risk)


def emit(dataset, rule, title, severity, observation, interpretation, groups, table,
         formula, recommendation, *, period="All usable rows", chart=None, limitations=(), diagnostic=None):
    source_rows = set().union(*groups.values())
    relevant = {
        "Missing values", "Exact duplicate rows", "Invalid or negative metrics",
        "Invalid or incomplete dates", "Conflicting post IDs", "Partial engagement definition",
        "Multiple engagement definitions", "Days without records",
    }
    inherited = tuple(
        f"{issue.name}. {issue.detail}" for issue in dataset.issues
        if issue.name in relevant and (period != "All usable rows" or issue.name not in {
            "Invalid or incomplete dates", "Days without records"
        })
    )
    confidence = "Stronger descriptive support" if len(source_rows) >= 30 and not inherited else "Directional"
    if "interactions" in dataset.frame and ("engagement" in title.casefold() or "engagement" in formula.casefold()):
        formula += f" Engagement definition for this source: {dataset.interactions}."
    full_limitations = (*limitations, *inherited)
    if "post_id" not in dataset.frame:
        full_limitations += ("Per-row results assume that each source row represents one published post.",)
    finding_id = f"{rule}-{dataset.id}"
    evidence = Evidence(f"E-{finding_id}", dataset.id, groups, table, formula, period, chart, diagnostic)
    finding = Finding(finding_id, rule, title, severity, observation, interpretation, evidence,
                      len(source_rows), confidence, full_limitations, recommendation)
    return Result(finding, observation)


def _periods(frame, options):
    if "date" not in frame or not len(frame):
        return None
    if frame["date"].notna().mean() < options.thresholds.dates_coverage:
        return None
    scope = options.scope
    explicit = (scope.previous_period, scope.current_period) if scope and scope.previous_period else None
    windows = period_windows(frame, options.days, options.calendar_months, explicit=explicit)
    if not windows:
        return None
    if min(len(windows.previous), len(windows.current)) < options.thresholds.minimum_period_posts:
        return None
    return windows


def _missing_period(options):
    window = "two completed calendar months" if options.calendar_months else f"two {options.days}-day windows"
    if options.scope and options.scope.previous_period:
        window = "the two specified comparison periods"
    return unavailable(f"Needs {window} within source coverage, at least "
                       f"{options.thresholds.minimum_period_posts} posts per period, and "
                       f"{options.thresholds.dates_coverage:.0%} valid dates.")


def _paired(windows, options, candidates):
    return [metric for metric in _selected_metrics(options, candidates) if all(
        adequate(period, metric, minimum=options.thresholds.minimum_period_posts,
                 completeness=options.thresholds.completeness)
        for period in (windows.previous, windows.current)
    )]


def _period_table(windows, metric):
    rows, groups = [], {}
    for label, part in ((windows.previous_label, windows.previous), (windows.current_label, windows.current)):
        values = metric_values(part, metric)
        groups[label] = _rows(part.loc[values.index])
        missing = part.index.difference(values.index, sort=False)
        if len(missing):
            groups[f"{label} (metric missing; volume only)"] = tuple(map(int, missing))
        rows.append({
            "Period": label, "Published": len(part), "Metric rows": len(values),
            "Total": float(values.sum()), "Per post": float(values.mean()), "Median": float(values.median()),
        })
    return pd.DataFrame(rows), groups


def comparison_summary(frame, options):
    windows = _periods(frame, options)
    if windows is None:
        return pd.DataFrame()
    tables = []
    candidates = tuple(METRICS) if options.scope and options.scope.metrics else ("interactions", "reach", "impressions", "views")
    for metric in _paired(windows, options, candidates):
        table, _ = _period_table(windows, metric)
        table.insert(0, "Metric", METRICS[metric])
        table["Calendar days"] = [windows.previous_days, windows.current_days]
        table["Total per calendar day"] = table["Total"] / table["Calendar days"]
        tables.append(table)
    return pd.concat(tables, ignore_index=True) if tables else pd.DataFrame()


def _platform_diagnostic(windows, metric, minimum):
    if "platform" not in windows.previous:
        return None
    parts = []
    for period in (windows.previous, windows.current):
        measured = period.loc[period[metric].notna()]
        if measured["platform"].isna().any():
            return None
        grouped = measured.groupby("platform")[metric].agg(["count", "mean"])
        if grouped.empty or grouped["count"].lt(minimum).any():
            return None
        parts.append(grouped)
    prior, current = parts
    if len(prior) < 2 or not prior.index.equals(current.index):
        return None
    prior_share = prior["count"] / prior["count"].sum()
    current_share = current["count"] / current["count"].sum()
    return pd.DataFrame({
        "Platform": prior.index, "Prior measured": prior["count"].to_numpy(),
        "Current measured": current["count"].to_numpy(), "Prior mean": prior["mean"].to_numpy(),
        "Current mean": current["mean"].to_numpy(),
        "Mix contribution": ((current_share - prior_share) * prior["mean"]).to_numpy(),
        "Within-platform contribution": (current_share * (current["mean"] - prior["mean"])).to_numpy(),
    })


def aggregate(dataset, frame, options):
    windows = _periods(frame, options)
    if windows is None:
        return _missing_period(options)
    minimum_change = options.thresholds.meaningful_change
    metrics = _paired(windows, options, ("interactions", "reach", "impressions"))
    if not metrics:
        return unavailable("Needs the same engagement, reach, or impressions metric with sufficient coverage in both periods.")
    candidates = []
    for metric in metrics:
        table, groups = _period_table(windows, metric)
        before, after = table.iloc[0], table.iloc[1]
        total, efficiency, volume = (change(before[key], after[key]) for key in ("Total", "Per post", "Published"))
        daily_total = change(before["Total"] / windows.previous_days, after["Total"] / windows.current_days)
        daily_volume = change(before["Published"] / windows.previous_days, after["Published"] / windows.current_days)
        if (total is not None and efficiency is not None and total >= minimum_change
                and daily_total >= minimum_change and efficiency <= -minimum_change
                and volume > 0 and daily_volume > 0):
            candidates.append((metric, table, groups, total, efficiency, volume, daily_total, daily_volume))
    if not candidates:
        return checked("No eligible metric rose in total while falling by the required amount per measured post.")
    metric, table, groups, total, efficiency, volume, daily_total, daily_volume = max(candidates, key=lambda item: -item[4])
    name = _metric_name(metric)
    diagnostic = _platform_diagnostic(windows, metric, options.thresholds.group_minimum)
    interpretation = "Higher publishing volume coincided with lower yield per post and may obscure declining content efficiency."
    action = "Review the extra publishing slots against the prior period by account and format."
    experiment = "Hold cadence constant on one platform and compare posts matched for format and paid support."
    if diagnostic is not None:
        within = float(diagnostic["Within-platform contribution"].sum())
        mix = float(diagnostic["Mix contribution"].sum())
        if abs(within) < 1e-8:
            interpretation = f"The platform mix explains the observed change in mean {name}. Within-platform means were stable in aggregate."
            action = "Review the platform allocation against the campaign objective before changing creative."
            experiment = "Compare the current mix with a matched week at the prior platform mix and the same total publishing volume."
        else:
            interpretation += (f" Platform mix contributed {mix:+.1f} {name} per post and within-platform changes "
                               f"contributed {within:+.1f}.")
            weakest = diagnostic.sort_values("Within-platform contribution").iloc[0]
            action = f"Review {weakest['Platform']} first, matching posts by format and paid support across the two windows."
    adjustment = ""
    if windows.previous_days != windows.current_days:
        table["Calendar days"] = [windows.previous_days, windows.current_days]
        adjustment = (f" Per calendar day, total {name} rose {_percentage(daily_total)} "
                      f"and publishing volume rose {_percentage(daily_volume)}.")
    return emit(
        dataset, "aggregate", f"{name.capitalize()} rose while efficiency fell",
        "High" if -efficiency >= options.thresholds.strong_change else "Medium",
        f"Total {name} rose {_percentage(total)}, while {name} per measured post fell "
        f"{_percentage(-efficiency)}. Publishing volume rose {_percentage(volume)}.{adjustment}",
        interpretation,
        groups, table, "Total sums observed values. Per post = total ÷ posts with the metric. "
        "Change = (current − prior) ÷ prior. Publishing volume counts all dated rows in each window. "
        "Daily totals and volume are checked when the periods differ in calendar length. When available, "
        "mix = the change in platform share multiplied by its prior mean. Within-platform = the mean change "
        "multiplied by current share.",
        recommend(action, "Improve yield from the publishing calendar.", experiment,
                  f"{name.capitalize()} per measured post plus total {name}"),
        period=windows.label, chart=("Period", "Per post"), diagnostic=diagnostic,
        limitations=("Export boundaries and platform mix can affect results. Full export coverage is unverified.",),
    )


def grouped(dataset, frame, options, rule, grouping, candidates):
    if grouping not in frame:
        return unavailable(f"Map a {grouping} column or supply source text for category inference.")
    thresholds = options.thresholds
    selected = []
    if options.scope and options.scope.metrics and rule != "platform":
        candidates = tuple(METRICS)
    for metric in _selected_metrics(options, candidates):
        table = compare_groups(frame, grouping, metric, thresholds.group_minimum, thresholds.completeness)
        if len(table) < 2:
            continue
        top, low = table.iloc[0], table.iloc[-1]
        difference = (top["Median"] - low["Median"]) / top["Median"] if top["Median"] > 0 else 0
        selected.append((difference, metric, table))
    if not selected:
        return unavailable(f"Needs two groups with at least {thresholds.group_minimum} measured posts "
                           f"and {thresholds.completeness:.0%} metric coverage each.")
    difference, metric, table = max(selected, key=lambda item: item[0])
    if difference < thresholds.meaningful_change:
        return checked("Eligible group medians were within the investigation threshold.")
    top, low = table.iloc[0], table.iloc[-1]
    name = _metric_name(metric)
    eligible_rows = frame[frame[grouping].isin(table["Group"])]
    measured_rows = eligible_rows[eligible_rows[metric].notna()]
    groups = {str(group): _rows(part) for group, part in measured_rows.groupby(grouping)}
    excluded_metric = eligible_rows[eligible_rows[metric].isna()]
    if len(excluded_metric):
        groups["Metric missing; volume only"] = _rows(excluded_metric)
    if rule == "campaign":
        title = f"{low['Group']} trailed on median {name}"
        meaning = "Compare the totals against publishing volumes before reallocating campaign resources."
        action = f"Review the contents and publishing mix of {low['Group']}."
    else:
        title = f"{top['Group']} led {grouping} comparisons on median {name}"
        meaning = "The difference is descriptive and can help choose what to test within the same context."
        action = f"Compare matched {top['Group']} and {low['Group']} posts in a controlled publishing test."
    disjoint_platforms = False
    if rule in ("format", "category") and "platform" in measured_rows:
        left = set(measured_rows.loc[measured_rows[grouping].eq(top["Group"]), "platform"].dropna())
        right = set(measured_rows.loc[measured_rows[grouping].eq(low["Group"]), "platform"].dropna())
        disjoint_platforms = bool(left and right and not left & right)
        if disjoint_platforms:
            title = f"{grouping.capitalize()} comparison has no shared platform"
            meaning = "The leading and trailing groups occur on different platforms. This comparison cannot isolate a format or topic effect."
            action = f"Test {top['Group']} and {low['Group']} on the same platform before changing the content mix."
    return emit(
        dataset, rule, title,
        "Informational" if disjoint_platforms else "High" if rule == "campaign" and difference >= thresholds.strong_change else "Medium",
        f"{top['Group']} had median {name} of {_number(top['Median'])} ({top['Rows']} measured posts). "
        f"{low['Group']} had {_number(low['Median'])} ({low['Rows']} posts), {_percentage(difference)} lower.",
        meaning, groups, table, "Median is the middle measured value per group. Gap = "
        "(higher median − lower median) ÷ higher median. Totals cover measured rows only.",
        recommend(action, f"Improve median {name} with a comparable publishing mix.",
                  f"Hold platform and placement constant while comparing {top['Group']} with {low['Group']}.",
                  f"Median {name} per measured post"),
        chart=("Group", "Median"),
        limitations=("Cross-group differences may reflect audience size, paid support, platform, or timing.",),
    )


def format_effect(dataset, frame, options):
    return grouped(dataset, frame, options, "format", "format", ("interactions", "reach", "shares", "saves"))


def campaign(dataset, frame, options):
    return grouped(dataset, frame, options, "campaign", "campaign", ("interactions", "reach", "impressions"))


def category(dataset, frame, options):
    if "category" in frame:
        frame = frame.loc[~frame["category"].str.casefold().eq("other")]
    return grouped(dataset, frame, options, "category", "category", ("interactions", "reach", "shares", "saves"))


def platform(dataset, frame, options):
    if not options.platform_compatible:
        return unavailable("Confirm that platforms use matching interaction definitions before comparing them.")
    if not dataset.components:
        return unavailable("Provide equivalent engagement counts for each platform.")
    return grouped(dataset, frame, options, "platform", "platform", ("interactions",))


def standouts(dataset, frame, options):
    keys = [key for key in ("platform", "format") if key in frame]
    if not keys:
        return unavailable("Map platform or format to form comparable peer groups.")
    minimum = options.thresholds.group_minimum + 1
    metric = _metric(frame, options, minimum=minimum)
    if not metric:
        return unavailable(f"Needs at least {minimum} measured posts with engagement, reach, impressions, or views.")
    records, groups, eligible = [], {}, 0
    for label, part in frame.groupby(keys, dropna=True):
        if not adequate(part, metric, minimum=minimum, completeness=options.thresholds.completeness):
            continue
        values = metric_values(part, metric)
        peer_label = " / ".join(map(str, label if isinstance(label, tuple) else (label,)))
        ordered = values.sort_values(kind="stable")
        ranks = np.arange(len(ordered))
        # Removing one item shifts the positions of the remaining middle items.
        left, right = (len(ordered) - 2) // 2, (len(ordered) - 1) // 2
        observed = ordered.to_numpy()
        baseline = (observed[left + (ranks <= left)] + observed[right + (ranks <= right)]) / 2
        eligible += 1
        hits = (baseline > 0) & (observed >= 2.5 * baseline)
        if hits.any():
            groups[f"Peer group · {peer_label}"] = _rows(part.loc[values.index])
        for row, value, median in zip(ordered.index[hits], observed[hits], baseline[hits]):
            item = {"Source row": int(row), "Peers": peer_label, "Peer rows": len(values) - 1,
                    "Value": float(value), "Peer median": float(median), "Multiple": float(value / median)}
            for key, column in (("category", "Category"), ("campaign", "Campaign")):
                if key in frame and pd.notna(part.at[row, key]):
                    item[column] = part.at[row, key]
            records.append(item)
    if not eligible:
        return unavailable(f"Needs a comparable group with at least {minimum} measured posts.")
    if not records:
        return checked("No post reached 2.5 times its leave-one-out peer median.")
    table = pd.DataFrame(records).sort_values("Multiple", ascending=False, kind="stable").reset_index(drop=True)
    groups["Standout posts"] = tuple(map(int, table["Source row"]))
    best = table.iloc[0]
    shared = []
    for field in ("Category", "Campaign"):
        if field in table:
            counts = table[field].value_counts()
            if len(counts) and counts.iloc[0] > 1:
                shared.append(f"{counts.index[0]} appears in {counts.iloc[0]} standouts")
    name = _metric_name(metric)
    return emit(
        dataset, "standouts", "Posts substantially outperformed comparable peers", "Medium",
        f"{len(table)} posts reached at least 2.5 times their peer median for {name}. "
        f"The strongest was source row {best['Source row']} at {best['Multiple']:.1f}×."
        + (" " + ". ".join(shared) + "." if shared else ""),
        "Inspect the standout creative for attributes that can be reproduced and tested.",
        groups, table, "Post value ÷ median of other measured posts in the same matched platform and/or format. "
        "The post itself is excluded from its baseline.",
        recommend("Review the standout rows for repeatable creative choices.",
                  "Test whether standout performance can recur.",
                  "Recreate one observable creative choice in several new posts matched for platform and format.",
                  f"Median {name} relative to a matched peer group"),
        chart=("Source row", "Multiple"),
        limitations=("Peer matching does not control for spend, audience, creative quality, or distribution.",),
    )


def anomaly(dataset, frame, options):
    metric = _metric(frame, options, minimum=options.thresholds.robust_minimum)
    if not metric:
        return unavailable(f"Needs at least {options.thresholds.robust_minimum} measured posts for a robust baseline.")
    values = metric_values(frame, metric)
    q1, q3 = map(float, values.quantile([0.25, 0.75]))
    spread = q3 - q1
    if spread <= 0:
        return checked("Interquartile range is zero. Outlier flags were withheld.")
    lower, upper = q1 - 3 * spread, q3 + 3 * spread
    flagged = values[(values < lower) | (values > upper)]
    if flagged.empty:
        return checked("No observations fell outside the outer IQR fences.")
    table = pd.DataFrame({
        "Source row": flagged.index, "Value": flagged.to_numpy(),
        "Direction": np.where(flagged.to_numpy() > upper, "High", "Low"),
        "Q1": q1, "Q3": q3, "Lower fence": lower, "Upper fence": upper,
    }).sort_values("Value", ascending=False, ignore_index=True)
    name = _metric_name(metric)
    return emit(
        dataset, "anomaly", f"Unusual {name} observations warrant review", "Medium",
        f"{len(flagged)} of {len(values)} measured posts fell beyond the outer IQR fences for {name}.",
        "An extreme value can reflect exceptional distribution or an export issue. Source context is needed.",
        {"Baseline posts": tuple(map(int, values.index)), "Flagged posts": tuple(map(int, flagged.index))},
        table, "Outer fences are Q1 − 3 × IQR and Q3 + 3 × IQR. IQR = Q3 − Q1.",
        recommend("Check flagged records against the source platform and publishing log.",
                  "Separate genuine performance shifts from export anomalies.",
                  "Compare the same post IDs in a fresh export and tag documented distribution changes.",
                  f"Verified {name} per flagged post", "Next source-data refresh"),
        chart=("Source row", "Value"),
        limitations=("The IQR baseline pools measured rows in the dataset. Subgroups may have different distributions.",),
    )


def concentration(dataset, frame, options):
    if not _metric(frame, options, ("interactions",), minimum=options.thresholds.robust_minimum):
        return unavailable(f"Needs at least {options.thresholds.robust_minimum} engagement observations.")
    values = metric_values(frame, "interactions").sort_values(ascending=False, kind="stable")
    total = float(values.sum())
    if total <= 0:
        return checked("There was no positive engagement to assess concentration.")
    count = max(1, int(np.ceil(len(values) * 0.10)))
    leading, rest = values.iloc[:count], values.iloc[count:]
    share = float(leading.sum() / total)
    if share < options.thresholds.concentration:
        return checked("The leading 10% of measured posts did not reach the concentration threshold.")
    top_label = f"Leading {count} posts"
    table = pd.DataFrame({
        "Group": [top_label, "Other measured posts"], "Rows": [count, len(rest)],
        "Engagement": [float(leading.sum()), float(rest.sum())],
        "Engagement share": [share, 1 - share],
    })
    return emit(
        dataset, "concentration", "Engagement is concentrated in a small share of posts",
        "High" if share >= 0.50 else "Medium",
        f"The leading {count} of {len(values)} measured posts accounted for {_percentage(share)} of engagement.",
        "A few successful posts may make overall totals volatile. Track typical performance alongside totals.",
        {top_label: tuple(map(int, leading.index)), "Other measured posts": tuple(map(int, rest.index))},
        table, "Take the highest-engagement ceiling(10% × measured rows), then divide their engagement by the measured total.",
        recommend("Add median engagement and top-post share to the weekly scorecard.",
                  "Improve the repeatability of portfolio performance.",
                  "Test a repeatable series and compare the median and top-post share against the prior period.",
                  "Median engagement and share generated by the leading 10% of posts"),
        chart=("Group", "Engagement share"),
    )


def publishing(dataset, frame, options):
    if "date" not in frame or not frame["date"].notna().any():
        return unavailable("Map valid publishing dates. Timestamped rows are needed for time-of-day analysis.")
    dated = frame.loc[frame["date"].notna()].copy()
    if dated["date"].dt.normalize().nunique() < 7:
        return unavailable("Needs posts across at least seven distinct publishing dates.")
    dated["weekday"] = dated["date"].dt.day_name()
    daily_volume = dated.groupby(dated["date"].dt.normalize())["date"].transform("size")
    dated["cadence"] = np.where(daily_volume > daily_volume.median(), "Higher-volume day", "Typical or lower-volume day")
    timed = dated.loc[dated["has_time"]].copy()
    start = (timed["date"].dt.hour // 6) * 6
    timed["time block"] = start.map(lambda hour: f"{hour:02}:00–{hour + 6:02}:00 UTC")
    candidates, eligible = [], False
    thresholds = options.thresholds
    for dimension, part in (("weekday", dated), ("time block", timed), ("cadence", dated)):
        metric = _metric(part, options)
        if not metric:
            continue
        table = compare_groups(part, dimension, metric, thresholds.group_minimum, thresholds.completeness)
        if len(table) >= 2:
            eligible = True
            top, low = table.iloc[0], table.iloc[-1]
            if top["Median"] > 0:
                gap = (top["Median"] - low["Median"]) / top["Median"]
                candidates.append((gap, dimension, metric, table, part))
    if not eligible:
        return unavailable("Needs at least two weekday, timestamp, or daily-volume groups with sufficient samples.")
    if not candidates or max(item[0] for item in candidates) < thresholds.meaningful_change:
        return checked("Eligible publishing groups did not differ by the required median gap.")
    _, dimension, metric, table, part = max(candidates, key=lambda item: item[0])
    top, low = table.iloc[0], table.iloc[-1]
    name = _metric_name(metric)
    groups = {group: _rows(part.loc[part[dimension].eq(group) & part[metric].notna()]) for group in table["Group"]}
    volume_only = part[part[dimension].isin(table["Group"]) & part[metric].isna()]
    if len(volume_only):
        groups["Metric missing; volume only"] = _rows(volume_only)
    if dimension == "cadence":
        groups["Dated cadence baseline"] = _rows(dated)
    table.insert(0, "Dimension", dimension)
    return emit(
        dataset, "publishing", f"Publishing {dimension} was associated with performance", "Informational",
        f"{top['Group']} had median {name} of {_number(top['Median'])} ({top['Rows']} measured posts), "
        f"compared with {_number(low['Median'])} for {low['Group']} ({low['Rows']} posts).",
        "Schedule and performance were associated during the observed period. Post mix may influence the difference.",
        groups, table, "Median measured value by UTC weekday, six-hour UTC block, or daily volume relative "
        "to the post-weighted median daily post count. Only timestamps with a supplied time enter time blocks.",
        recommend("Validate the observed schedule pattern in matched publishing slots.",
                  "Find a repeatable scheduling effect.",
                  "Alternate matched creatives across the two observed scheduling groups.",
                  f"Median {name} within matched creative and platform groups"),
        chart=("Group", "Median"),
        limitations=("Times are UTC. Unknown local time zones and audience geography can change the pattern.",),
    )


def composition(dataset, frame, options):
    if options.scope and options.scope.metrics and options.scope.metrics != ["interactions"]:
        return unavailable("Composition compares multiple engagement components. Select Engagement for this operation.")
    windows = _periods(frame, options)
    if windows is None:
        return _missing_period(options)
    fields = [field for field in ("likes", "comments", "shares", "saves") if field in frame]
    if len(fields) < 2:
        return unavailable("Map at least two separate components from likes, comments, shares, and saves.")
    groups, shares, rows = {}, {}, []
    for period, part in ((windows.previous_label, windows.previous), (windows.current_label, windows.current)):
        complete = part.dropna(subset=fields)
        total = complete[fields].sum()
        if (len(complete) < options.thresholds.minimum_period_posts
                or len(complete) < len(part) * options.thresholds.completeness or total.sum() <= 0):
            return unavailable("Both periods need enough complete component rows and positive observed interactions.")
        groups[period] = _rows(complete)
        shares[period] = total / total.sum()
        for field in fields:
            rows.append({"Period": period, "Component": field, "Count": float(total[field]),
                         "Share": float(shares[period][field]), "Complete posts": len(complete)})
    difference = shares[windows.current_label] - shares[windows.previous_label]
    biggest = difference.abs().idxmax()
    gap = float(difference[biggest])
    if abs(gap) < options.thresholds.mix_shift:
        return checked("No measured component changed by the required percentage-point threshold.")
    return emit(
        dataset, "composition", f"{biggest.title()} shifted as a share of engagement", "Medium",
        f"{biggest.title()} moved from {_percentage(shares[windows.previous_label][biggest])} to "
        f"{_percentage(shares[windows.current_label][biggest])}, a {abs(gap) * 100:.1f} percentage-point "
        f"{'increase' if gap > 0 else 'decrease'}.",
        "The interaction mix changed. Creative calls to action and platform mix are hypotheses to test.",
        groups, pd.DataFrame(rows), "Component share = component sum ÷ sum of mapped component counts "
        f"({', '.join(fields)}) on rows complete for every component. Compare percentage points.",
        recommend(f"Investigate which posts drove the shift in {biggest}.",
                  "Align interactions with the intended audience action.",
                  "Compare matched posts with and without a call to the intended action.",
                  f"{biggest.title()} per post and proportion of measured interactions"),
        period=windows.label,
        limitations=("Composition only describes the listed components. Export coverage and platform mix are unverified.",),
    )


def deterioration(dataset, frame, options):
    windows = _periods(frame, options)
    if windows is None:
        return _missing_period(options)
    choices, measured = [], _paired(windows, options, ("interactions", "reach", "impressions", "views"))
    if not measured:
        return unavailable("Needs comparable engagement, reach, impressions, or views in both periods.")
    for metric in measured:
        table, groups = _period_table(windows, metric)
        gap = change(table.at[0, "Median"], table.at[1, "Median"])
        if gap is not None and gap <= -options.thresholds.meaningful_change:
            choices.append((gap, metric, table, groups))
    if not choices:
        return checked("No eligible median declined by the investigation threshold from a positive baseline.")
    gap, metric, summary, groups = min(choices, key=lambda choice: choice[0])
    name = _metric_name(metric)
    summary.insert(0, "Segment", "All measured posts")
    grouping = next((field for field in ("campaign", "format", "category") if field in frame), None)
    notable = ""
    if grouping:
        parts, declines = [summary], []
        previous_groups = dict(iter(windows.previous.groupby(grouping)))
        current_groups = dict(iter(windows.current.groupby(grouping)))
        group_names = previous_groups.keys() & current_groups.keys()
        for group in sorted(group_names):
            segment = replace(windows, previous=previous_groups[group], current=current_groups[group])
            if _paired(segment, options, (metric,)):
                table, _ = _period_table(segment, metric)
                table.insert(0, "Segment", str(group))
                parts.append(table)
                movement = change(table.at[0, "Median"], table.at[1, "Median"])
                if movement is not None and movement <= -options.thresholds.meaningful_change:
                    declines.append((movement, group))
        if declines:
            movement, group = min(declines)
            notable = f" Within {group}, the measured median declined {_percentage(-movement)}."
        summary = pd.concat(parts, ignore_index=True)
    return emit(
        dataset, "deterioration", f"Median {name} declined across the comparison windows",
        "High" if -gap >= options.thresholds.strong_change else "Medium",
        f"Median {name} fell {_percentage(-gap)} from {_number(summary.at[0, 'Median'])} "
        f"to {_number(summary.at[1, 'Median'])}.{notable}",
        "A declining median signals weaker typical performance. Segment trends are descriptive alongside the overall median.",
        groups, summary, "Compare medians per measured post. Relative change = (current median − prior median) "
        "÷ prior median. Segment rows use the same sample and coverage checks as the headline comparison.",
        recommend("Review the declining segments and prioritize one for a matched retest.",
                  "Recover typical post performance within a consistent segment.",
                  "Repeat an earlier strong creative template within the same segment and platform.",
                  f"Median {name} per post vs. the prior comparable window"),
        period=windows.label, chart=("Period", "Median"),
        limitations=("Changes in the set of published posts, paid distribution, and export coverage can affect the comparison.",),
    )


def ranked_posts(dataset, frame, options):
    scope = options.scope
    if not scope or len(scope.metrics) != 1:
        return unavailable("Select a measured metric to rank individual posts.")
    metric = scope.metrics[0]
    values = metric_values(frame, metric)
    if values.empty:
        return unavailable(f"{METRICS[metric]} is unavailable on the matching records. Map {METRICS[metric]} or choose a measured metric.")
    ascending = scope.direction == "ascending"
    ordered = values.sort_values(ascending=ascending, kind="stable").head(scope.limit)
    name = METRICS[metric]
    table = pd.DataFrame({"Source row": ordered.index, name: ordered.to_numpy()})
    for field, label in (("post_id", "Post ID"), *DIMENSIONS.items()):
        if field in frame:
            table[label] = frame.loc[ordered.index, field].to_numpy()
    if "date" in frame:
        date_column = dataset.mapping.get("date")
        raw_dates = (
            dataset.source.raw[date_column].reindex(ordered.index).map(text_value)
            if date_column in dataset.source.raw else pd.Series(index=ordered.index, dtype=object)
        )
        ambiguous_rows = set(dataset.ambiguous_rows)
        date_labels = []
        for row, value in frame.loc[ordered.index, "date"].items():
            raw_value = raw_dates.get(row)
            if pd.notna(value):
                has_time = bool(frame.at[row, "has_time"]) if "has_time" in frame else False
                label = value.strftime("%Y-%m-%d %H:%M UTC" if has_time else "%Y-%m-%d")
            elif raw_value is None or pd.isna(raw_value):
                label = "Not provided"
            elif row in ambiguous_rows and dataset.date_mode in ("auto", "iso", "excel"):
                label = f"Excluded ambiguous · {raw_value}"
            else:
                label = f"Unparsed · {raw_value}"
            date_labels.append(label)
        date_by_row = dict(zip(ordered.index, date_labels))
        table["Date (UTC)"] = date_labels
    labels = []
    for row in ordered.index:
        record = frame.loc[row]
        post_id = record.get("post_id")
        caption = record.get("caption")
        if pd.notna(post_id) and str(post_id).strip():
            label = f"Post {str(post_id).strip()}"
        elif pd.notna(caption) and str(caption).strip():
            text = " ".join(str(caption).split())
            label = text[:60].rstrip() + ("…" if len(text) > 60 else "")
        elif "Date (UTC)" in table:
            date_label = date_by_row[row]
            label = f"Post · {date_label}" if date_label != "Not provided" and not date_label.startswith(
                ("Unparsed ·", "Excluded ambiguous ·")
            ) else f"Post at source row {row}"
        else:
            label = f"Post at source row {row}"
        labels.append(label)
    duplicates = pd.Series(labels).duplicated(keep=False).tolist()
    table["Post"] = [
        f"{label} · source row {row}" if duplicate else label
        for label, row, duplicate in zip(labels, ordered.index, duplicates)
    ]
    leader = table.iloc[0]
    reference = str(leader["Post ID"]) if "Post ID" in table and pd.notna(leader["Post ID"]) else f"row {leader['Source row']}"
    adjective = "Lowest" if ascending else "Highest"
    tied = int(values.eq(leader[name]).sum())
    tie_note = f" {tied} posts shared that value." if tied > 1 else ""
    return emit(
        dataset, "rank", f"{adjective} {name.lower()} posts in scope", "Informational",
        f"Returned {len(ordered)} of {len(values)} posts with measured {name.lower()} from {len(frame)} matching records. "
        f"{reference} ranked first with {_number(leader[name])} {name.lower()}.{tie_note}",
        "This identifies the requested posts for review. Distribution, audience size, and publishing conditions can affect the order.",
        {"Ranked posts": tuple(map(int, ordered.index))}, table,
        f"Sort measured {name.lower()} per post {scope.direction}. Ties follow source order. Missing metric values are omitted.",
        recommend(f"Review {reference} and the other ranked posts in their original placements.",
                  f"Identify a repeatable change in {name.lower()} among the selected posts.",
                  f"Retest a specific creative or distribution choice from {reference} on matched placements.",
                  f"{name} per matched post"),
        chart=("Post", name),
    )


def breakdown(dataset, frame, options):
    scope = options.scope
    if not scope or len(scope.metrics) != 1:
        return unavailable("Select a measured metric for the breakdown.")
    metric = scope.metrics[0]
    if metric not in frame or not frame[metric].notna().any():
        return unavailable(f"{METRICS[metric]} is unavailable on the matching records.")
    if metric == "followers" and scope.statistic == "total":
        return unavailable("Follower counts are snapshots. Select median or mean for this breakdown.")
    if any(field not in frame for field in scope.group_by):
        return unavailable("Map all selected grouping dimensions before comparing groups.")
    working = frame.assign(_whole_scope="Matching records") if not scope.group_by else frame
    fields = list(scope.group_by) or ["_whole_scope"]
    partitions = working.groupby(fields, sort=True, dropna=True)
    rows, membership, volume = [], {}, {}
    stat = scope.statistic.title()
    for label, group in partitions:
        measured = metric_values(group, metric)
        if measured.empty:
            continue
        name = " / ".join(map(str, label if isinstance(label, tuple) else (label,)))
        display = name
        suffix = 2
        while display in membership:
            display = f"{name} ({suffix})"
            suffix += 1
        rows.append({"Group": display, "Matched": len(group), "Measured": len(measured),
                     "Total": float(measured.sum()), "Median": float(measured.median()), "Mean": float(measured.mean())})
        membership[display] = tuple(map(int, measured.index))
        volume[display] = tuple(map(int, group.index.difference(measured.index, sort=False)))
    if not rows:
        return unavailable("No matching records have both the selected metric and group fields.")
    table = pd.DataFrame(rows).sort_values(
        [stat, "Group"], ascending=[scope.direction == "ascending", True], ignore_index=True,
    ).head(scope.limit)
    if metric == "followers":
        table = table.drop(columns="Total")
    groups = {label: membership[label] for label in table["Group"]}
    for label in table["Group"]:
        if volume[label]:
            groups[f"{label} (metric missing)"] = volume[label]
    first = table.iloc[0]
    name = METRICS[metric]
    return emit(
        dataset, "breakdown", f"{name} across the selected scope", "Informational",
        f"{first['Group']} ranked first on {stat.lower()} {name.lower()} "
        f"({_number(first[stat])} from {first['Measured']} measured records). "
        f"Showing {len(table)} of {len(rows)} measured groups.",
        "These are descriptive groups. Check sample coverage and placement before treating a ranking as a performance effect.",
        groups, table, f"Sort groups {scope.direction} by {stat.lower()} {name.lower()}. "
        "Totals, means and medians are calculated on measured records. Group volumes include rows with a missing value.",
        recommend(f"Review the source records for {first['Group']} and compare like placements.",
                  "Find a measurable pattern that can inform a publishing decision.",
                  "Repeat one well-documented content choice in a matched cohort and compare its result.",
                  f"{stat} {name.lower()}"),
        chart=("Group", stat),
        limitations=("Summed post reach can count the same person across posts.",) if metric == "reach" else (),
    )


def compared_periods(dataset, frame, options):
    scope = options.scope
    if not scope or len(scope.metrics) != 1:
        return unavailable("Select the metric to compare across periods.")
    metric = scope.metrics[0]
    windows = _periods(frame, options)
    if windows is None:
        return _missing_period(options)
    if metric == "followers":
        return unavailable("Followers are per-post snapshots. Use a grouped median or mean comparison.")
    if not _paired(windows, options, (metric,)):
        return unavailable(f"Both windows need sufficient measured {METRICS[metric].lower()} on matching records.")
    table, groups = _period_table(windows, metric)
    table["Calendar days"] = [windows.previous_days, windows.current_days]
    table["Total per calendar day"] = table["Total"] / table["Calendar days"]
    before, after = table.iloc[0], table.iloc[1]
    name = METRICS[metric]
    group_note = ""
    if scope.group_by:
        dimensions = list(scope.group_by)
        if any(field not in frame for field in dimensions):
            return unavailable("Map all requested dimensions before comparing periods by group.")
        previous = dict(iter(windows.previous.groupby(dimensions)))
        current = dict(iter(windows.current.groupby(dimensions)))
        qualified = []
        statistic = {"total": "Total", "median": "Median", "mean": "Per post"}[scope.statistic]
        for label in sorted(previous.keys() & current.keys()):
            pair = replace(windows, previous=previous[label], current=current[label])
            if not _paired(pair, options, (metric,)):
                continue
            group_table, _ = _period_table(pair, metric)
            group_table["Calendar days"] = [windows.previous_days, windows.current_days]
            group_table["Total per calendar day"] = group_table["Total"] / group_table["Calendar days"]
            label_text = " / ".join(map(str, label if isinstance(label, tuple) else (label,)))
            group_table.insert(0, "Group", label_text)
            qualified.append((group_table.at[1, statistic], label_text, group_table))
        if not qualified:
            return unavailable("No group has enough measured records in both periods. Change the grouping or dates.")
        ordered = sorted(qualified, key=lambda item: (
            -item[0] if scope.direction == "descending" else item[0], item[1],
        ))
        table.insert(0, "Group", "All matching records")
        table = pd.concat([table, *(item[2] for item in ordered[:scope.limit])], ignore_index=True)
        group_note = f" Showing {min(scope.limit, len(ordered))} of {len(ordered)} eligible groups."
    return emit(
        dataset, "compare", f"{name} across the selected periods", "Informational",
        f"Median {name.lower()} moved from {_number(before['Median'])} to {_number(after['Median'])} "
        f"across {before['Metric rows']} and {after['Metric rows']} measured posts.{group_note}",
        "Compare the medians and daily totals alongside publishing volumes. A difference in observational data does not establish cause.",
        groups, table, "Per post = measured total divided by measured posts. Daily total = measured total divided by "
        "calendar days. Medians summarize measured posts in each window.",
        recommend(f"Compare the strongest and weakest observed {name.lower()} by format and platform.",
                  "Identify a plausible within-segment change worth testing.",
                  "Repeat the period comparison on comparable campaign or platform cohorts.",
                  f"Median {name.lower()} per measured post"),
        period=windows.label, chart=("Period", "Median"),
        limitations=("Calendar boundaries describe the selected windows. Export completeness remains unverified.",),
    )

OPERATIONS = {
    "aggregate": aggregate, "format": format_effect, "standouts": standouts, "campaign": campaign,
    "anomaly": anomaly, "concentration": concentration, "publishing": publishing,
    "composition": composition, "deterioration": deterioration, "platform": platform, "category": category,
    "rank": ranked_posts, "breakdown": breakdown, "compare": compared_periods,
}


def investigate(datasets: list[Dataset], rules, objective, planner, options=Options(), overrides=None, ai_categories=None):
    audit = Investigation(objective, planner)
    unknown = set(rules) - OPERATIONS.keys()
    if unknown:
        raise ValueError("The investigation contains an unsupported operation.")
    for dataset in datasets:
        if dataset.kind == "Audience comments":
            continue
        frame = categorized(dataset, (overrides or {}).get(dataset.id), (ai_categories or {}).get(dataset.id))
        for rule in dict.fromkeys(rules):
            requested = list(dict.fromkeys(options.scope.metrics)) if options.scope and options.scope.metrics else []
            metrics = requested or [None]
            for metric in metrics:
                metric_scope = options.scope.model_copy(update={"metrics": [metric]}) if metric and options.scope else options.scope
                settings = replace(options, scope=metric_scope)
                if dataset.kind == "Campaign performance" and "post_id" not in frame:
                    result = unavailable("A campaign export needs distinct post IDs for per-post rules. "
                                         "Upload post-level records or review aggregate rows in the Data Workspace.")
                elif metric and metric_values(frame, metric).empty:
                    result = unavailable(f"{METRICS[metric]} is unavailable on matching records.")
                else:
                    result = OPERATIONS[rule](dataset, frame, settings)
                if finding := result.finding:
                    finding = replace(finding, metric=metric)
                    if len(metrics) > 1:
                        finding = replace(
                            finding, id=f"{finding.id}-{metric}",
                            evidence=replace(finding.evidence, id=f"{finding.evidence.id}-{metric}"),
                        )
                    audit.findings.append(finding)
                status = "Finding" if result.finding else "Unavailable" if result.unavailable else "Checked"
                label = OPERATION_LABELS[rule] + (f" · {METRICS[metric]}" if metric else "")
                audit.steps.append(Step(dataset.name, label, status, result.detail))
    audit.findings.sort(key=lambda finding: (SEVERITY[finding.severity], finding.rule != "aggregate",
                                             -finding.sample_size, finding.id))
    return audit
