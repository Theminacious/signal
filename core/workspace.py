"""Run a validated investigation on a single, auditable snapshot of matching rows."""

from dataclasses import dataclass, field, replace

import pandas as pd

from core.content import profile
from core.intelligence import audience_profile, competitor_profiles
from core.investigator import OPERATIONS, OPERATION_LABELS, Options, comparison_summary, investigate
from core.models import Dataset, Investigation, Step
from core.planner import AUXILIARY, propose, rank_findings
from core.scope import InvestigationSpec, ScopeError, matching_rows, scope_catalog, source_frames, source_scope_error


@dataclass
class WorkspaceAudit:
    investigation: Investigation
    datasets: list[Dataset]
    options: Options
    spec: InvestigationSpec = field(default_factory=lambda: InvestigationSpec(operations=[]))
    scope_anchor: pd.Timestamp | None = None
    matches: list[dict] = field(default_factory=list)
    scope_issues: list[str] = field(default_factory=list)
    overrides: dict = field(default_factory=dict)
    ai_categories: dict = field(default_factory=dict)
    categories: dict[str, pd.DataFrame] = field(default_factory=dict)
    periods: dict[str, pd.DataFrame] = field(default_factory=dict)
    competitor: dict[tuple[str, str], tuple[pd.DataFrame, pd.DataFrame]] = field(default_factory=dict)
    audience: dict = field(default_factory=dict)
    priorities: list[str] = field(default_factory=list)
    hypotheses: dict[str, str] = field(default_factory=dict)
    note: str | None = None

    @property
    def matching_records(self):
        return sum(item["Matching records"] for item in self.matches)

    @property
    def active_scope(self):
        return self.spec.summary(days=self.options.days, anchor=self.scope_anchor)


def source_eligible(data, spec):
    if data.kind == "Audience comments":
        return "audience" in spec.operations
    return bool(set(spec.operations) & (OPERATIONS.keys() | {"competitor"}))


def scoped_sources(datasets, frames, spec):
    matches, active = [], []
    eligible = [data for data in datasets if source_eligible(data, spec)]
    dated = [
        frames[data.id]["date"].dropna().max().normalize()
        for data in eligible
        if "date" in frames[data.id] and frames[data.id]["date"].notna().any()
        and source_scope_error(frames[data.id], spec) is None
    ] if spec.last_days else []
    anchor = max(dated) if dated else None
    for data in datasets:
        frame = frames[data.id]
        if not source_eligible(data, spec):
            detail = "Source type is outside the selected operations."
        else:
            detail = source_scope_error(frame, spec)
        scope = matching_rows(frame, spec, anchor) if detail is None else frame.iloc[0:0]
        if scope.empty and detail is None:
            detail = "No usable rows match the scope."
        matches.append({
            "Dataset": data.name, "Usable records": len(frame), "Matching records": len(scope),
            "Status": detail or "Included",
        })
        if len(scope):
            source = replace(data.source, raw=data.source.raw.loc[scope.index]) if spec.filters_rows else data.source
            # Preserve the original mapping state and classification provenance.
            active.append(replace(data, source=source, frame=data.frame.loc[scope.index]))
    return active, matches, anchor


def run_audit(
    datasets, objective, days=30, platform_compatible=False, competitor_compatible=False,
    overrides=None, request=None, ai_categories=None, *, spec=None, planner=None, scope_issues=None,
):
    frames = source_frames(datasets, overrides, ai_categories)
    if spec is None:
        spec, planner, scope_issues = propose(objective, scope_catalog(frames), request)
    issues = list(scope_issues or [])
    if spec.group_by and not set(spec.operations) & {"breakdown", "compare"}:
        raise ScopeError("Grouping is available in the grouped results and period comparison operations.")
    if spec.group_by and "rank" in spec.operations:
        raise ScopeError("Use grouped results to rank groups or remove grouping to rank individual posts.")
    pending = [data.name for data in datasets if source_eligible(data, spec) and data.dates_need_confirmation]
    if pending:
        raise ScopeError("Confirm the date interpretation in Data Workspace before auditing " + ", ".join(pending) + ".")
    options = Options(spec.comparison_days or days, spec.calendar_months, platform_compatible, scope=spec)
    work = WorkspaceAudit(
        Investigation(objective, planner or "Reviewed plan"), [], options, spec=spec, scope_issues=issues,
        overrides={source_id: changes.copy() for source_id, changes in (overrides or {}).items()},
        ai_categories={source_id: changes.copy() for source_id, changes in (ai_categories or {}).items()},
    )
    if issues:
        work.note = "No analysis ran because the requested scope has unresolved constraints. Review the scope or choose a supported analysis."
        return work
    if not spec.operations:
        work.note = "No supported operation matched this objective. Review the scope or choose a supported analysis."
        return work

    work.datasets, work.matches, work.scope_anchor = scoped_sources(datasets, frames, spec)
    performance_rules = [op for op in dict.fromkeys(spec.operations) if op in OPERATIONS]
    work.investigation = investigate(
        work.datasets, performance_rules, objective, work.investigation.planner, options, overrides, ai_categories,
    )
    work.investigation.steps.extend(
        Step(row["Dataset"], "Scope selection", "Unavailable", row["Status"])
        for row in work.matches if row["Status"] != "Included"
    )
    post_sources = [data for data in work.datasets if data.kind in ("Brand performance", "Campaign performance", "General marketing data")]
    performance = [data for data in post_sources if data.kind != "Campaign performance" or "post_id" in data.frame]
    peers = [data for data in work.datasets if data.kind == "Competitor performance"]
    comments = [data for data in work.datasets if data.kind == "Audience comments"]
    if performance_rules and (not spec.focused or "category" in performance_rules) and (
        not spec.metrics or set(spec.metrics) <= {"interactions", "reach", "shares", "saves"}
    ):
        work.categories = {data.id: profile(frames[data.id].loc[data.frame.index]) for data in performance}
    if set(spec.operations) & {"aggregate", "composition", "deterioration", "compare"}:
        for data in [*performance, *peers]:
            table = comparison_summary(data.frame, options)
            if not table.empty:
                work.periods[data.id] = table
    if "competitor" in spec.operations:
        for own in performance:
            for peer in peers:
                figures = competitor_profiles(own, peer, comparable=competitor_compatible, requested=spec.metrics)
                if not figures[0].empty:
                    work.competitor[(own.id, peer.id)] = figures
        detail = ("The requested metrics need compatible public counts on shared platforms and dates. "
                  "Confirm matching definitions or select a supported metric." if spec.metrics else
                  "Provide a brand source and a competitor source with a shared mapped platform.")
        work.investigation.steps.append(Step(
            "Selected sources", AUXILIARY["competitor"], "Checked" if work.competitor else "Unavailable",
            f"{len(work.competitor)} source pair(s) with a shared platform." if work.competitor else detail,
        ))
    if "audience" in spec.operations:
        if not spec.metrics:
            for data in comments:
                audience = audience_profile(data)
                if not audience.records.empty:
                    work.audience[data.id] = audience
        work.investigation.steps.append(Step(
            "Selected sources", AUXILIARY["audience"], "Checked" if work.audience else "Unavailable",
            f"Summarized comment themes in {len(work.audience)} dataset(s)." if work.audience else (
                "Audience themes analyze text. Run a separate theme investigation without performance metrics." if spec.metrics else
                "Select Audience comments data with a mapped text column and matching records."
            ),
        ))
    if performance_rules and not any(data.kind != "Audience comments" for data in work.datasets):
        work.investigation.steps.extend(
            Step("Selected sources", OPERATION_LABELS[operation], "Unavailable",
                 "No performance source has records that match the applied scope.")
            for operation in performance_rules
        )
    work.priorities, work.hypotheses, work.note = rank_findings(work.investigation.findings, request)
    return work


def executive_summary(work):
    findings = work.investigation.findings
    if findings:
        count = len(findings)
        headline = next((finding for finding in findings if finding.rule == "aggregate"), findings[0])
        return f"The audit surfaced {count} finding{'s' if count != 1 else ''}. {headline.observation}"
    auxiliary = []
    if work.competitor:
        auxiliary.append(f"{len(work.competitor)} compatible source pair(s) for competitor strategy review")
    if work.audience:
        auxiliary.append(f"recurring themes in {len(work.audience)} audience dataset(s)")
    if auxiliary:
        return "The review identified " + " and ".join(auxiliary) + "."
    if any(step.status == "Checked" for step in work.investigation.steps):
        if work.periods:
            return "Comparable periods were calculated. The available checks found no pattern that crossed the configured thresholds."
        return "The available analyses found no pattern that crossed the configured thresholds."
    return "The selected sources and objective did not produce an eligible analysis. Review the investigation steps for specific requirements."
