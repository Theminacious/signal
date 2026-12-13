"""SIGNAL's local Streamlit workspace."""

import importlib.util
import os
from html import escape
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from components.data_workspace import coverage, data_page
from components.findings import finding_card, findings_page
from components.intelligence import audience_page, competitor_page, content_page
from components.investigation import investigation_page
from components.report_builder import report_page
from components.styles import copy, inject, page, section, stat
from core.actions import action_plan
from core.importer import read_file
from core.metrics import metric_values
from core.planner import TEMPLATES, gemini_request
from core.schema import prepare
from core.scope import METRICS
from core.workspace import executive_summary, run_audit
from samples.generate_demo_data import FILES, FOLDER

st.set_page_config(page_title="SIGNAL · Audit workspace", layout="wide", initial_sidebar_state="auto")


def _public_demo_enabled():
    if os.getenv("SIGNAL_PUBLIC_DEMO") == "1":
        return True
    try:
        return str(st.secrets.get("SIGNAL_PUBLIC_DEMO", "")).strip() == "1"
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return False


PUBLIC_DEMO = _public_demo_enabled()
if not PUBLIC_DEMO:
    load_dotenv(Path(__file__).with_name(".env"))
inject()

PAGES = (
    "Overview", "New Investigation", "Audit Findings", "Content DNA", "Competitor Intelligence",
    "Audience Intelligence", "Reports", "Data Workspace", "Settings",
)
state = st.session_state
DEFAULTS = {
    "datasets": [], "origin": None, "overrides": {}, "mapping_versions": {}, "upload_version": 0,
    "work": None, "report": None, "report_selected": None, "report_edits": {},
    "report_title": None, "generated": None, "revision": 0, "ai_cache": {},
    "ai_categories": {}, "ai_audience": {},
}
for key, default in DEFAULTS.items():
    if key not in state:
        state[key] = default


def go(destination):
    state["page"] = destination


def invalidate():
    state.work = None
    state.report = None
    state.report_selected = None
    state.report_edits = {}
    state.report_title = None
    state.generated = None
    state.revision += 1


def open_finding(identifier):
    state.requested_finding = identifier
    for key in ("finding_source_filter", "finding_severity_filter"):
        state.pop(key, None)
    go("Audit Findings")


def settings_value(key, default=None):
    if value := os.getenv(key):
        return value
    try:
        return st.secrets.get(key, default)
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return default


def ai_context():
    if PUBLIC_DEMO:
        return None, "Disabled in public demo", False
    api_key = settings_value("GEMINI_API_KEY") or settings_value("GOOGLE_API_KEY")
    model = settings_value("GEMINI_MODEL", "gemini-3.5-flash-lite")
    try:
        dependency = importlib.util.find_spec("google.genai") is not None
    except ModuleNotFoundError:
        dependency = False
    return api_key, model, dependency


def optional_ai():
    key, model, installed = ai_context()
    return gemini_request(key, model, state.ai_cache) if key and installed else None


def start_demo():
    state.datasets = [
        prepare(source) for filename, kind in FILES
        for source in read_file(filename, (FOLDER / filename).read_bytes(), kind)
    ]
    state.origin = "demo"
    state.overrides = {}
    state.ai_categories = {}
    state.ai_audience = {}
    invalidate()
    state.work = run_audit(state.datasets, TEMPLATES["Full performance audit"],
                           platform_compatible=True, competitor_compatible=True)
    go("Overview")


def empty_overview():
    with st.container(key="welcome"):
        page("Turn data into decisions.",
             "Find the patterns that matter in your marketing data, trace them to the source, and share a report your team can use.",
             kicker="Marketing audit workspace")
    first, second = st.columns(2, gap="medium")
    with first, st.container(border=True):
        if PUBLIC_DEMO:
            section("Public synthetic workspace")
            copy("Explore fictional records and save synthetic reports. Private uploads and Gemini are disabled here.")
        else:
            section("Start with your data")
            copy("Bring CSV exports or Excel workbooks. Review detected columns, then investigate the metrics you care about.")
            st.button("Import your data", type="primary", on_click=go, args=("Data Workspace",))
    with second, st.container(border=True):
        section("Explore a sample audit")
        copy("Investigate 90 days of performance, competitor posts, and audience comments from a fictional smartphone brand.")
        st.button("Launch synthetic demo", on_click=start_demo)
    section("From source to report")
    st.html("""<div class="signal-steps">
        <div><strong>Check coverage</strong><span>Review dates, metrics, and gaps before comparing performance.</span></div>
        <div><strong>Verify the evidence</strong><span>Inspect exact calculations and the original records behind each finding.</span></div>
        <div><strong>Share decisions</strong><span>Edit the executive report and export it with suggested experiments.</span></div>
    </div>""")


def overview():
    if not state.datasets:
        empty_overview()
        return
    work = state.work
    page("Audit overview", "Review the main findings, decide what to test, and check the source coverage.",
         kicker="Synthetic demo · Aster Mobile" if state.origin == "demo" else "Current workspace")
    if work is None:
        st.info("Your datasets are ready to review. Run an investigation to generate an executive summary.")
        left, right, _ = st.columns([1, 1, 2])
        left.button("Review data quality", on_click=go, args=("Data Workspace",))
        right.button("New investigation", type="primary", on_click=go, args=("New Investigation",))
    else:
        st.html('<div class="signal-summary"><h2 class="signal-section">Executive summary</h2>'
                f'<p>{escape(executive_summary(work))}</p></div>')
        findings = work.investigation.findings
        metric = work.spec.metrics[0] if work.spec.metrics else "interactions"
        if work.spec.focused:
            st.caption(f"Focused investigation · {work.matching_records:,} matching records")
        main = next((data for data in work.datasets if data.kind == "Brand performance"), None)
        readouts = [(str(len(work.datasets)), "Datasets", "Selected for this audit"),
                    (f"{len(findings):,}", "Findings", "Thresholds met")]
        if main is not None:
            values = metric_values(main.frame, metric)
            if len(values):
                readouts.extend([(f"{len(main.frame):,}", "Usable brand records", coverage(main)),
                                 (f"{values.median():,.0f}", f"Median {METRICS[metric].lower()}", f"{len(values):,} measured brand rows")])
        cols = st.columns(len(readouts))
        for col, (value, label, note) in zip(cols, readouts):
            with col:
                stat(label, value, note)
        if findings:
            source_names = {data.id: data.name for data in work.datasets}
            left, right = st.columns([1.7, 1], gap="medium")
            with left:
                section("Priority findings")
                for finding in findings[:3]:
                    finding_card(finding, source_names[finding.evidence.dataset_id], open_finding)
                st.button("View all findings", on_click=go, args=("Audit Findings",))
            with right:
                section("Executive action plan")
                for decision in action_plan(work):
                    finding = decision.finding
                    with st.container(border=True):
                        recommendation = finding.recommendation
                        st.html(f'<p class="signal-meta">Priority {decision.priority} · {escape(finding.severity)}</p>'
                                f'<p class="signal-card-title">{escape(recommendation.action)}</p>'
                                f'<p class="signal-copy">{escape(finding.observation)}</p>'
                                f'<p class="signal-copy">{escape(recommendation.experiment)}</p>'
                                f'<p class="signal-meta">{escape(recommendation.metric)} · {escape(recommendation.evaluation)}</p>')
                        with st.expander("Evidence and limitations"):
                            st.text(decision.evidence)
                            st.text(recommendation.risk)
                            for limitation in finding.limitations:
                                st.text(limitation)
                            st.button("Open decision evidence", key=f"decision-{finding.id}",
                                      on_click=open_finding, args=(finding.id,))
                st.button("Open executive report", on_click=go, args=("Reports",), type="primary")
        else:
            left, center, right = st.columns(3)
            left.button("Review investigation steps", on_click=go, args=("Audit Findings",))
            if work.audience:
                center.button("Open audience themes", on_click=go, args=("Audience Intelligence",))
            if work.competitor:
                right.button("Open competitor comparison", on_click=go, args=("Competitor Intelligence",))
    with st.expander("Dataset coverage", expanded=work is None):
        by_id = {item.id for item in work.datasets} if work else set()
        for data in state.datasets:
            designation = " · selected for audit" if data.id in by_id else ""
            st.text(f"{data.name} · {len(data.frame):,} usable rows · {coverage(data)}{designation}")
        st.button("Open data workspace", on_click=go, args=("Data Workspace",))


def analysis_sources():
    return state.work.datasets if state.work and state.work.spec.focused else state.datasets


def settings():
    page("Settings", "Review local processing and the optional Gemini connection.")
    api_key, model, dependency = ai_context()
    with st.container(border=True):
        section("Investigation planning")
        if PUBLIC_DEMO:
            st.info("Investigation planning runs locally in this demo.")
        elif api_key and dependency:
            st.success("Gemini credentials are configured. Live access is checked when you opt in during an investigation.")
        elif api_key:
            st.info("A Gemini key is configured. Install dependencies from requirements-ai.txt to enable it.")
        else:
            st.info("Gemini is optional. Local investigation planning is active.")
        st.text(f"Configured model: {model}")
    with st.container(border=True):
        section("Session and data")
        if PUBLIC_DEMO:
            st.info("This public workspace is restricted to the bundled synthetic datasets. Use fictional text in report edits.")
        else:
            copy("Uploaded files are held in the current application session. Optional Gemini controls disclose "
                 "the objective, finding metadata, or limited text samples shared by that action.")
        st.text("Exports are generated for the active browser session. Public telemetry is disabled.")


if pending := state.pop("pending_page", None):
    go(pending)
with st.sidebar:
    st.html('<div class="brand-lockup"><div class="brand-mark" aria-hidden="true"><i></i><i></i><i></i><i></i></div>'
            '<div><div class="brand-name">SIGNAL</div><div class="brand-descriptor">Audit &amp; intelligence</div></div></div>')
    st.html('<div class="sidebar-label">Workspace</div>')
    destination = st.radio("Workspace navigation", PAGES, key="page", label_visibility="collapsed")
    st.divider()
    ai_key, _, ai_sdk = ai_context()
    status = "Gemini configured" if ai_key and ai_sdk else "Local analysis"
    scope = "Synthetic workspace" if state.origin == "demo" else (
        f"{len(state.datasets)} imported dataset{'s' if len(state.datasets) != 1 else ''}" if state.datasets else "No sources loaded"
    )
    st.html(f'<div class="sidebar-foot"><i></i><strong>{escape(status)}</strong><br>{escape(scope)}</div>')

renderers = {
    "Overview": overview,
    "New Investigation": lambda: investigation_page(state, invalidate, go, ai_context, public_demo=PUBLIC_DEMO),
    "Audit Findings": lambda: findings_page(state.work, go),
    "Content DNA": lambda: content_page(state, invalidate, optional_ai(), datasets=analysis_sources()),
    "Competitor Intelligence": lambda: competitor_page(state, datasets=analysis_sources()),
    "Audience Intelligence": lambda: audience_page(state, optional_ai(), datasets=analysis_sources()),
    "Reports": lambda: report_page(state, go),
    "Data Workspace": lambda: data_page(state, invalidate, go, public_demo=PUBLIC_DEMO),
    "Settings": settings,
}
renderers[destination]()
