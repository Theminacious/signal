"""Show the proposed investigation scope and let the analyst correct it before running."""

from hashlib import sha256

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from components.data_workspace import date_interpretation_controls
from components.styles import page, section
from core.planner import LABELS, TEMPLATES, gemini_request, propose
from core.scope import DIMENSIONS, METRICS, InvestigationSpec, ScopeError, scope_catalog, source_frames
from core.workspace import run_audit, scoped_sources, source_eligible

DATE_CHOICES = ("All records", "Relative lookback", "Explicit date range", "Two explicit comparison periods")


def _initial_date_choice(spec):
    if spec.previous_period:
        return "Two explicit comparison periods"
    if spec.last_days:
        return "Relative lookback"
    if spec.date_start or spec.date_end:
        return "Explicit date range"
    return "All records"


def _edit_scope(initial, catalog, key):
    left, right = st.columns(2)
    operations = left.multiselect("Analytical operations", list(LABELS), default=initial.operations,
                                  format_func=LABELS.get, key=f"{key}-operations")
    metrics = right.multiselect("Requested metrics", list(METRICS), default=initial.metrics,
                                format_func=METRICS.get, key=f"{key}-metrics")
    st.caption("Values within a filter are combined with OR. Different filters are combined with AND.")
    left, right = st.columns(2)
    filters = {}
    for index, (field, name) in enumerate(DIMENSIONS.items()):
        options = list(dict.fromkeys([*initial.filters.get(field, []), *catalog[field]]))
        chosen = (left if index % 2 == 0 else right).multiselect(
            name, options, default=initial.filters.get(field, []), key=f"{key}-filter-{field}",
        )
        if chosen:
            filters[field] = chosen
    left, right = st.columns(2)
    group_by = left.multiselect(
        "Group by", list(DIMENSIONS), default=initial.group_by, format_func=DIMENSIONS.get,
        max_selections=3, key=f"{key}-groups",
    )
    statistic = right.selectbox(
        "Aggregation per group", ["total", "median", "mean"],
        index=["total", "median", "mean"].index(initial.statistic),
        format_func=str.capitalize, key=f"{key}-statistic",
        help="Total sums measured values across posts. Median and mean summarize per-post values. Total is the default when unspecified.",
    )
    left, right = st.columns(2)
    order = left.selectbox("Ranking direction", ["descending", "ascending"],
                           index=int(initial.direction == "ascending"), format_func=str.capitalize,
                           key=f"{key}-order")
    limit = right.number_input("Result limit per metric and source", min_value=1, max_value=100,
                               value=initial.limit, step=1, key=f"{key}-limit")

    date_choice = st.selectbox("Date scope", DATE_CHOICES, index=DATE_CHOICES.index(_initial_date_choice(initial)),
                               key=f"{key}-date-choice")
    fields = {}
    if date_choice == "Relative lookback":
        fields["last_days"] = st.number_input("Days ending on the latest eligible export date (UTC)",
                                              min_value=1, max_value=730, value=initial.last_days or 7,
                                              key=f"{key}-lookback")
    elif date_choice == "Explicit date range":
        left, right = st.columns(2)
        fields["date_start"] = left.date_input("Start date (UTC)", value=initial.date_start,
                                              format="YYYY-MM-DD", key=f"{key}-start")
        fields["date_end"] = right.date_input("End date (UTC)", value=initial.date_end,
                                             format="YYYY-MM-DD", key=f"{key}-end")
        if not any(fields.values()):
            raise ScopeError("Enter at least one date boundary for the explicit date range.")
    elif date_choice == "Two explicit comparison periods":
        for label, slug, period in (("Earlier", "previous_period", initial.previous_period),
                                    ("Later", "current_period", initial.current_period)):
            left, right = st.columns(2)
            start = left.date_input(f"{label} period starts (UTC)", value=period.start if period else None,
                                    format="YYYY-MM-DD", key=f"{key}-{slug}-start")
            end = right.date_input(f"{label} period ends (UTC)", value=period.end if period else None,
                                   format="YYYY-MM-DD", key=f"{key}-{slug}-end")
            fields[slug] = {"start": start, "end": end} if start and end else None
        if not all(fields.values()):
            raise ScopeError("Enter the start and end date for both comparison periods.")
    if date_choice != "Two explicit comparison periods":
        modes = ["Adjacent day windows", "Two completed calendar months"]
        compare_mode = st.selectbox("Comparison mode", modes, index=int(initial.calendar_months), key=f"{key}-compare")
        if compare_mode == modes[1]:
            fields["calendar_months"] = True
        else:
            fields["comparison_days"] = st.number_input("Days per comparison window", min_value=7, max_value=180,
                                                        value=initial.comparison_days or 30,
                                                        key=f"{key}-compare-days")
    return InvestigationSpec(
        operations=operations, filters=filters, metrics=metrics, direction=order,
        limit=limit, group_by=group_by, statistic=statistic, **fields,
    )


def _example_questions(datasets, catalog):
    examples = ["Check whether growth is healthy"]
    has_reach = any("reach" in data.frame for data in datasets if data.kind != "Audience comments")
    if has_reach and "Instagram" in catalog.get("platform", []) and "Reel" in catalog.get("format", []) and catalog.get("campaign"):
        campaign = catalog["campaign"][0]
        examples.append(f"Which Instagram Reels in the {campaign} campaign had the highest reach in the last 7 days?")
    elif catalog.get("campaign"):
        examples.append(TEMPLATES["Prioritize campaigns"])
    if any(data.kind == "Competitor performance" for data in datasets):
        examples.append(TEMPLATES["Compare competitor content"])
    if any(data.kind == "Audience comments" for data in datasets):
        examples.append(TEMPLATES["Find recurring customer concerns"])
    return examples[:4]


def _use_example_question(question):
    st.session_state["ask_objective_text"] = question


def scope_summary(work):
    section("Applied investigation scope")
    st.text(work.investigation.objective)
    st.caption(f"{work.matching_records:,} matching records · {work.investigation.planner}")
    for label, value in work.active_scope:
        st.text(f"{label} · {value}")
    for issue in work.scope_issues:
        st.warning(issue)
    if work.matches:
        st.dataframe(pd.DataFrame(work.matches), width="stretch", hide_index=True)


def investigation_page(state, invalidate, go, ai_context, *, public_demo=False):
    page("Ask SIGNAL", "Ask a plain-English question about your marketing data, review what SIGNAL will check, and run.")
    if not state.datasets:
        st.info("Load your data or try the sample audit from Overview first.")
        st.button("Manage Data", on_click=go, args=("Data Workspace",), type="primary")
        return

    all_frames = source_frames(state.datasets, state.overrides, state.ai_categories)
    all_catalog = scope_catalog(all_frames)
    examples = _example_questions(state.datasets, all_catalog)
    if "ask_objective_text" not in state:
        state["ask_objective_text"] = TEMPLATES["Full performance audit"]

    objective = st.text_area(
        "Audit objective", key="ask_objective_text",
        height=90, max_chars=1500,
        placeholder="e.g. Which Instagram Reels in the Nova Launch campaign had the highest reach in the last 7 days?",
        help="Include a platform, format, campaign, metric, or date range for a focused question.",
    ).strip()
    st.caption("Or start with an example question from your data:")
    ex_cols = st.columns(len(examples))
    for index, (col, question) in enumerate(zip(ex_cols, examples)):
        col.button(question, key=f"example-q-{state.revision}-{index}", width="stretch",
                   on_click=_use_example_question, args=(question,))
    if public_demo:
        st.caption("Public demo mode · ask questions about the fictional Aster Mobile datasets.")

    labels = {item.id: item.name for item in state.datasets}
    source_key = f"investigation-sources-{state.origin}-{state.revision}"
    selected = state.get(source_key, list(labels))
    datasets = [item for item in state.datasets if item.id in selected]

    frames = source_frames(datasets, state.overrides, state.ai_categories) if datasets else {}
    catalog = scope_catalog(frames) if frames else {field: [] for field in DIMENSIONS}
    objective_key = sha256(repr((state.revision, objective, selected)).encode()).hexdigest()[:16]
    api_key, model, installed = ai_context()
    request = None
    ai_scope = state.get("ai_scope")
    use_ai_scope = False
    consent = False
    if api_key and installed and objective and datasets:
        consent = st.checkbox(
            "Use Gemini for this investigation",
            help="The planning request shares your objective and the supported analysis vocabulary. "
                 "If you run the reviewed plan, limited finding metadata can be shared for prioritization.",
        )
        if consent:
            request = gemini_request(api_key, model, state.ai_cache)
            use_ai_scope = bool(ai_scope and ai_scope[0] == objective_key)
    initial, planner, issues = ai_scope[1] if use_ai_scope else (
        propose(objective, catalog) if objective and datasets else (InvestigationSpec(operations=[]), "Local plan", [])
    )
    editor_key = objective_key + ("-gemini" if use_ai_scope else "-local")

    spec = initial
    spec_error = None
    with st.expander("Advanced controls & filters", expanded=bool(issues)):
        preset = st.selectbox("Investigation template", ["Custom objective", *TEMPLATES], key=f"template-{state.revision}")
        if preset != "Custom objective" and st.button("Load selected template", key=f"load-template-{state.revision}"):
            state["ask_objective_text"] = TEMPLATES[preset]
            st.rerun()
        selected = st.multiselect("Data sources", list(labels), default=list(labels), format_func=labels.get, key=source_key)
        datasets = [item for item in state.datasets if item.id in selected]
        if api_key and installed:
            if st.button("Interpret with Gemini", disabled=not consent or not objective or not datasets):
                with st.spinner("Preparing a scope for you to review…"):
                    state.ai_scope = (objective_key, propose(objective, catalog, request))
                    st.rerun()
        else:
            st.caption("Local planning is active. All calculations run in Python.")
        if datasets and objective:
            try:
                spec = _edit_scope(initial, catalog, editor_key)
            except (ValidationError, ScopeError) as exc:
                spec_error = exc.errors(include_url=False)[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        compat_default = state.origin == "demo"
        platform = st.checkbox("The selected exports use matching engagement definitions across platforms",
                               value=compat_default, key=f"platform-compat-{state.origin}")
        competitor = st.checkbox("My brand and competitor exports use matching definitions for public engagement metrics",
                                 value=compat_default, key=f"run-peer-compat-{state.origin}")

    if not datasets or not objective:
        st.caption("Enter a question above (or pick an example) and ensure at least one source is selected.")
        return
    if spec_error:
        st.error(spec_error)
        return

    pending = [item for item in datasets if source_eligible(item, spec) and item.dates_need_confirmation]
    if pending:
        st.warning("Confirm ambiguous dates before running. SIGNAL will not guess their order.")
        for item in pending:
            with st.expander(f"Resolve dates · {item.name}", expanded=True):
                date_interpretation_controls(item, state, invalidate, prefix="ask-")
    for issue in issues:
        st.warning(issue)
    accept_edits = st.checkbox(
        "Use the edited scope and omit the unsupported parts of my request", key=f"{editor_key}-confirm-limits",
    ) if issues else True

    checks = []
    if not spec.operations:
        checks.append("Select a supported operation in Advanced controls & filters.")
    if {"rank", "breakdown", "compare"} & set(spec.operations) and not spec.metrics:
        checks.append("Select the exact metric or metrics to measure in Advanced controls & filters.")
    if spec.group_by and not {"breakdown", "compare"} & set(spec.operations):
        checks.append("Use Grouped results or Compare periods to apply grouping.")
    if "rank" in spec.operations and spec.group_by:
        checks.append("Remove individual-post ranking when grouping is selected. Use Compare grouped results instead.")
    for issue in checks:
        st.info(issue)

    _, matches, anchor = scoped_sources(datasets, frames, spec)
    matched_total = sum(row["Matching records"] for row in matches)
    matched_sources = sum(1 for row in matches if row["Matching records"] > 0)
    section("What SIGNAL will check")
    st.caption(f"Plain-language scope · {matched_total:,} matching records across {matched_sources} of {len(matches)} selected sources.")
    for label, value in spec.summary(anchor=anchor):
        if label == "Selected metrics" and value == "Eligible metrics for each enabled rule":
            label, value = "Metrics", "Suitable available measures for each check"
        st.text(f"{label} · {value}")
    if spec.operations:
        st.caption("Checks · " + ", ".join(LABELS[op] for op in spec.operations))
    with st.expander("Source match breakdown"):
        st.dataframe(pd.DataFrame(matches), width="stretch", hide_index=True)
    if st.button("Run investigation", type="primary", disabled=bool(pending or checks or not accept_edits)):
        try:
            with st.spinner("Running the reviewed investigation and assembling evidence…"):
                work = run_audit(
                    datasets, objective, platform_compatible=platform, competitor_compatible=competitor,
                    overrides=state.overrides, request=request, ai_categories=state.ai_categories, spec=spec, planner=planner,
                )
        except ScopeError as exc:
            st.error(str(exc))
            return
        if issues:
            work.scope_issues = list(issues)
        invalidate()
        state.work = work
        state.pending_page = "Audit Findings"
        st.rerun()
