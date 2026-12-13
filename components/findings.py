"""Finding cards, investigation traces, and the interactive evidence explorer."""

from html import escape

import pandas as pd
import streamlit as st

from components.downloads import session_download
from components.investigation import scope_summary

from components.charts import evidence_chart
from components.styles import page, section
from core.content import categorized
from core.exports import csv_bytes, evidence_records, findings_table
from core.investigator import OPERATION_LABELS


def finding_card(finding, source, open_finding=None, *, show_interpretation=False):
    with st.container(border=True):
        high = " high" if finding.severity in ("High", "Critical") else ""
        takeaways = ""
        if show_interpretation:
            takeaways = f'<p class="signal-copy"><strong>What this means:</strong> {escape(finding.interpretation)}</p>'
        st.html(f'<span class="signal-rule{high}">{escape(finding.severity)}</span>'
                f'<span class="signal-meta">{escape(OPERATION_LABELS[finding.rule])}</span>'
                f'<h3 class="signal-card-title">{escape(finding.title)}</h3>'
                f'<p class="signal-copy">{escape(finding.observation)}</p>'
                f'{takeaways}'
                f'<span class="signal-meta">{escape(source)} · {finding.sample_size:,} supporting rows</span>')
        if open_finding:
            st.button("View supporting evidence", key=f"open-{finding.id}", on_click=open_finding, args=(finding.id,))


def trace(work):
    section("Investigation steps")
    if not work.investigation.steps:
        st.info("No supported operation was selected.")
        return
    steps = pd.DataFrame([{
        "Source": step.dataset, "Operation": step.operation, "Status": step.status, "Result": step.detail,
    } for step in work.investigation.steps])
    st.caption(f"Objective planner · {work.investigation.planner}")
    st.dataframe(steps, width="stretch", hide_index=True,
                 column_config={"Result": st.column_config.TextColumn(width="large")})
    if work.periods:
        section("Period comparisons")
        st.caption("Totals and medians use measured posts. Daily totals use all calendar days in the listed period.")
        for data in work.datasets:
            if data.id in work.periods:
                with st.expander(data.name):
                    table = work.periods[data.id]
                    st.dataframe(table, width="stretch", hide_index=True)
                    session_download("Download period comparison CSV", lambda: csv_bytes(table),
                                       "signal-period-comparison.csv", "text/csv", key=f"period-{data.id}")


def findings_page(work, go):
    page("Audit findings", "Review observations, their supporting records, and what to test next.")
    if work is None:
        st.info("Run an investigation to see findings and evidence.")
        st.button("Ask SIGNAL", on_click=go, args=("New Investigation",), type="primary")
        return
    results = work.investigation.findings
    by_id = {data.id: data for data in work.datasets}
    if work.note:
        st.info(work.note)
    with st.expander("Investigation objective and scope", expanded=work.spec.focused):
        scope_summary(work)
    findings_tab, steps_tab = st.tabs(["Findings and evidence", "Investigation steps"])
    with steps_tab:
        trace(work)
    with findings_tab:
        if not results:
            st.info("No performance finding was generated. Check the investigation steps for eligibility and thresholds.")
            return
        sources = dict.fromkeys(by_id[result.evidence.dataset_id].name for result in results)
        cols = st.columns([1.1, .85, 2.1])
        chosen = cols[0].selectbox("Source", ["All sources", *sources])
        severity = cols[1].selectbox("Severity", ["All severities", *dict.fromkeys(item.severity for item in results)])
        visible = [item for item in results
                   if (chosen == "All sources" or by_id[item.evidence.dataset_id].name == chosen)
                   and (severity == "All severities" or item.severity == severity)]
        if not visible:
            st.info("No findings match these filters.")
            return
        ids = [item.id for item in visible]
        requested = st.session_state.pop("requested_finding", None)
        if requested in ids:
            st.session_state["evidence_selected"] = requested
        if st.session_state.get("evidence_selected") not in ids:
            st.session_state["evidence_selected"] = ids[0]
        lookup = {item.id: item for item in visible}
        selected_id = cols[2].selectbox(
            "Finding", ids, key="evidence_selected",
            format_func=lambda key: f"{lookup[key].title} · {by_id[lookup[key].evidence.dataset_id].name}",
        )
        session_download("Export filtered findings CSV", lambda: csv_bytes(findings_table(visible)),
                           "signal-findings.csv", "text/csv", key="filtered-findings")
        if work.priorities:
            titles = [item.title for item in visible if item.id in work.priorities]
            if titles:
                with st.expander("Gemini-suggested priorities"):
                    for title in titles:
                        st.text(title)
        finding = lookup[selected_id]
        dataset = by_id[finding.evidence.dataset_id]
        finding_card(finding, dataset.name)
        observation_tab, evidence_tab, recommendation_tab = st.tabs(["Interpretation", "Evidence explorer", "Experiment"])
        with observation_tab:
            section("What this means")
            st.text(finding.interpretation)
            section("What to do next")
            st.text(finding.recommendation.action)
            st.markdown(f"**Descriptive confidence** · {finding.confidence}")
            if finding.limitations:
                section("What to verify")
                for limitation in finding.limitations:
                    st.text(f"• {limitation}")
            if hypothesis := work.hypotheses.get(finding.id):
                section("Gemini-suggested follow-up")
                st.text(hypothesis)
        with evidence_tab:
            section("Calculation and source records")
            st.caption(f"{finding.evidence.id} · {finding.evidence.period}")
            evidence_chart(finding)
            percent_columns = {
                name: st.column_config.NumberColumn(format="percent") for name in finding.evidence.table.columns
                if name in {"Share", "Engagement share"}
            }
            st.dataframe(finding.evidence.table, width="stretch", hide_index=True, column_config=percent_columns)
            st.text(finding.evidence.formula)
            if finding.evidence.diagnostic is not None:
                section("Platform mix and within-platform change")
                st.dataframe(finding.evidence.diagnostic, width="stretch", hide_index=True)
            rows = evidence_records(dataset, finding)
            selected_group = st.selectbox("Evidence group", ["All supporting records", *finding.evidence.groups])
            if selected_group != "All supporting records":
                rows = rows[rows["_source_row"].isin(finding.evidence.groups[selected_group])]
            st.caption(f"{len(rows):,} original records in this view. The export includes every matching row.")
            st.dataframe(rows.head(300).astype("string"), width="stretch", hide_index=True)
            session_download("Download supporting records CSV", lambda: csv_bytes(rows),
                               f"{finding.evidence.id}-records.csv", "text/csv", key="evidence-original")
            with st.expander("Normalized calculation inputs"):
                frame = categorized(dataset, work.overrides.get(dataset.id), work.ai_categories.get(dataset.id))
                inputs = frame.loc[rows["_source_row"]].reset_index()
                st.caption("Includes the mapped inputs and any category corrections used by this audit.")
                st.dataframe(inputs.head(300), width="stretch", hide_index=True)
                session_download("Download normalized inputs CSV", lambda: csv_bytes(inputs),
                                   f"{finding.evidence.id}-inputs.csv", "text/csv", key="evidence-normalized")
            if finding.limitations:
                with st.expander("Calculation limitations"):
                    for limitation in finding.limitations:
                        st.text(limitation)
        with recommendation_tab:
            recommendation = finding.recommendation
            for label, value in [
                ("Recommended action", recommendation.action), ("Business objective", recommendation.objective),
                ("Suggested experiment", recommendation.experiment), ("Metric to monitor", recommendation.metric),
                ("Evaluation window", recommendation.evaluation), ("Risks and limitations", recommendation.risk),
            ]:
                st.markdown(f"**{label}**")
                st.text(value)
