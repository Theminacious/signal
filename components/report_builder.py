"""Editable report text with synchronized executive exports."""

from dataclasses import replace

import pandas as pd
import streamlit as st

from components.downloads import session_download

from components.styles import page, section
from core.exports import csv_bytes, findings_table
from reports.generator import build_report, to_markdown, to_pdf


def report_page(state, go):
    page("Reports", "Download a ready-to-share executive PDF immediately, or customize sections and narrative below.")
    if state.work is None:
        st.info("Ask SIGNAL or run an audit first to assemble a report from verified calculations.")
        st.button("Ask SIGNAL", on_click=go, args=("New Investigation",), type="primary")
        return
    if state.report is None:
        state.report = build_report(state.work, synthetic=state.origin == "demo")
    report = state.report
    sections = {part.title: part for part in report.sections}
    if state.report_selected is None:
        state.report_selected = list(sections)
    section("Download executive report")
    if state.generated is None:
        updated = replace(report, title=state.report_title or report.title)
        try:
            state.generated = (
                to_pdf(updated, state.report_edits, state.report_selected),
                to_markdown(updated, state.report_edits, state.report_selected),
            )
        except (ValueError, TypeError, UnicodeError, RuntimeError):
            st.error("The report could not be generated. Shorten oversized sections or update their formatting and retry.")
    if state.generated:
        pdf, markdown = state.generated
        cols = st.columns(3)
        with cols[0]:
            session_download("Download PDF", pdf, "signal-audit-report.pdf", "application/pdf",
                             type="primary", width="stretch", key="report-pdf")
        with cols[1]:
            session_download("Download Markdown", markdown, "signal-audit-report.md", "text/markdown",
                             width="stretch", key="report-markdown")
        with cols[2]:
            session_download("Download findings CSV", lambda: csv_bytes(findings_table(state.work.investigation.findings)),
                             "signal-findings.csv", "text/csv", width="stretch",
                             key="report-findings", disabled=not state.work.investigation.findings)
    with st.expander("Customize report sections and narrative"):
        with st.form(f"report-{state.revision}"):
            title = st.text_input("Report title", value=state.report_title or report.title, max_chars=140)
            include = st.multiselect("Sections to include", list(sections), default=state.report_selected)
            st.caption("Edit the report narrative below. Each section keeps its supporting tables.")
            for part in report.sections:
                with st.expander(part.title, expanded=part.title == "Executive summary"):
                    st.text_area(
                        f"{part.title} narrative", value=state.report_edits.get(part.title, part.text),
                        height=140, max_chars=max(40_000, len(part.text)), key=f"edit-{state.revision}-{part.title}",
                    )
            if st.form_submit_button("Apply report edits", type="primary"):
                if not title.strip() or not include:
                    st.error("Enter a report title and include at least one section.")
                else:
                    state.report_title = title.strip()
                    state.report_selected = include
                    state.report_edits = {
                        part.title: state[f"edit-{state.revision}-{part.title}"]
                        for part in report.sections
                    }
                    state.generated = None
                    st.success("Report edits applied. All exports use the saved version.")
                    st.rerun()
    with st.expander("Preview saved report"):
        for section_name in state.report_selected:
            part = sections[section_name]
            st.subheader(part.title)
            st.text(state.report_edits.get(part.title, part.text))
            for table in part.tables:
                if table.caption:
                    st.caption(table.caption)
                st.dataframe(pd.DataFrame(table.rows, columns=table.headers), hide_index=True, width="stretch")
