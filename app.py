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
from core.metrics import change, metric_values
from core.planner import TEMPLATES, gemini_request
from core.schema import prepare
from core.scope import METRICS
from core.workspace import executive_summary, run_audit
from live_data.workspace import pilot_enabled
from live_data.hosted import hosted_database_enabled, hosted_meta_enabled, is_hosted
from samples.generate_demo_data import FILES, FOLDER

st.set_page_config(page_title="SIGNAL · Market intelligence", layout="wide", initial_sidebar_state="auto")


def _public_demo_enabled():
    if is_hosted():
        return _SIGNAL_HOSTED_DEMO
    if os.getenv("SIGNAL_PUBLIC_DEMO") == "1":
        return True
    try:
        return str(st.secrets.get("SIGNAL_PUBLIC_DEMO", "")).strip() == "1"
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return False


PUBLIC_DEMO = _public_demo_enabled()
if not PUBLIC_DEMO and not is_hosted():
    load_dotenv(Path(__file__).with_name(".env"))
inject()

PAGES = (
    "Overview", "New Investigation", "Audit Findings", "Content DNA", "Competitor Intelligence",
    "Audience Intelligence", "Reports", "Data Workspace", "Settings",
)
NAV_LABELS = {
    "Overview": "Overview",
    "New Investigation": "Ask SIGNAL",
    "Audit Findings": "Audit Findings",
    "Content DNA": "Content Performance",
    "Competitor Intelligence": "Competitors",
    "Audience Intelligence": "Audience Feedback",
    "Reports": "Reports",
    "Data Workspace": "Manage Data",
    "Settings": "Settings",
}
if is_hosted():
    STORAGE_ENABLED = not PUBLIC_DEMO and hosted_database_enabled()
    LIVE_ENABLED = not PUBLIC_DEMO and hosted_meta_enabled()
else:
    LIVE_ENABLED = not PUBLIC_DEMO and os.getenv("SIGNAL_PRIVATE_LIVE") == "1"
    STORAGE_ENABLED = LIVE_ENABLED
if not is_hosted() and not PUBLIC_DEMO and pilot_enabled():
    from components.pilot import require_pilot_access

    require_pilot_access()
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
        page("Turn marketing exports into clear decisions.",
             "See why your social performance changed, verify every number against your posts, and export an executive report in minutes.",
             kicker="Personal marketing audit assistant")
    first, second = st.columns(2, gap="medium")
    with first, st.container(border=True):
        if PUBLIC_DEMO:
            section("Try a sample brand audit")
            copy("Explore 90 days of fictional social posts, competitor benchmarks, and customer comments for Aster Mobile—no files required.")
            st.button("Try a sample audit", type="primary", on_click=start_demo)
        else:
            section("Analyze your own exports")
            copy("Upload CSV or Excel files of your posts (include a date, platform, and engagement metrics like likes, comments, shares, or reach). "
                 "You can also add competitor posts or audience comments.")
            st.button("Import your data", type="primary", on_click=go, args=("Data Workspace",))
    with second, st.container(border=True):
        if PUBLIC_DEMO:
            section("Public synthetic workspace")
            copy("Private file uploads and Gemini AI calls are disabled on this hosted demo. To audit your own CSV/Excel exports, run SIGNAL locally.")
        else:
            section("Explore a sample audit first")
            copy("See how SIGNAL works with 90 days of fictional performance, competitor posts, and customer comments for Aster Mobile.")
            st.button("Try a sample audit", on_click=start_demo)
    section("How it works")
    st.html("""<div class="signal-steps">
        <div><strong>1. Load or sample data</strong><span>Confirm your columns and dates once so every comparison is accurate.</span></div>
        <div><strong>2. Surface what changed</strong><span>Spot efficiency drops, winning formats, and campaign gaps backed by source rows.</span></div>
        <div><strong>3. Export a clean report</strong><span>Download a ready-to-share PDF, Markdown summary, or supporting CSV.</span></div>
    </div>""")


def _overview_readouts(work):
    findings = work.investigation.findings
    metric = work.spec.metrics[0] if work.spec.metrics else "interactions"
    aggregate = next((item for item in findings if item.rule == "aggregate"), None)
    if aggregate is not None and len(aggregate.evidence.table) >= 2:
        table = aggregate.evidence.table
        before, after = table.iloc[0], table.iloc[1]
        total_delta = change(before["Total"], after["Total"])
        per_post_delta = change(before["Per post"], after["Per post"])
        volume_delta = change(before["Published"], after["Published"])
        high_count = sum(1 for item in findings if item.severity in ("High", "Critical"))
        if total_delta is not None and per_post_delta is not None and volume_delta is not None:
            return [
                (f"{total_delta:+.1%}", "Total engagement change",
                 f"{before['Total']:,.0f} → {after['Total']:,.0f} across windows"),
                (f"{per_post_delta:+.1%}", "Engagement per post",
                 f"{before['Per post']:,.1f} → {after['Per post']:,.1f} per measured post"),
                (f"{volume_delta:+.1%}", "Publishing volume",
                 f"{int(before['Published']):,} → {int(after['Published']):,} posts"),
                (f"{len(findings):,}", "Findings surfaced",
                 f"{high_count} high priority · {len(work.datasets)} datasets"),
            ]
    main = next((data for data in work.datasets if data.kind == "Brand performance"), None)
    readouts = [
        (str(len(work.datasets)), "Datasets", "Selected for this audit"),
        (f"{len(findings):,}", "Findings", "Thresholds met"),
    ]
    if main is not None:
        values = metric_values(main.frame, metric)
        if len(values):
            readouts.extend([
                (f"{len(main.frame):,}", "Usable brand posts", coverage(main)),
                (f"{values.median():,.0f}", f"Median {METRICS[metric].lower()}", f"{len(values):,} measured posts"),
            ])
    return readouts


def overview():
    if not state.datasets:
        empty_overview()
        return
    work = state.work
    page("Audit overview", "Start with the biggest performance shifts, see what they mean, and decide what to do next.",
         kicker="Synthetic demo · Aster Mobile" if state.origin == "demo" else "Current workspace")
    if work is None:
        st.info("Your datasets are ready. Ask SIGNAL a question or review data quality to generate findings.")
        left, right, _ = st.columns([1, 1, 2])
        left.button("Manage Data", on_click=go, args=("Data Workspace",))
        right.button("Ask SIGNAL", type="primary", on_click=go, args=("New Investigation",))
    else:
        top_left, top_right = st.columns([3, 1], gap="medium", vertical_alignment="center")
        with top_left:
            st.html('<div class="signal-summary"><h2 class="signal-section">Executive summary</h2>'
                    f'<p>{escape(executive_summary(work))}</p></div>')
        with top_right:
            st.button("Create executive report", on_click=go, args=("Reports",), type="primary", width="stretch")
            st.button("Ask a follow-up", on_click=go, args=("New Investigation",), width="stretch")
        findings = work.investigation.findings
        if work.spec.focused:
            st.caption(f"Focused investigation · {work.matching_records:,} matching records")
        readouts = _overview_readouts(work)
        cols = st.columns(len(readouts))
        for col, (value, label, note) in zip(cols, readouts):
            with col:
                stat(label, value, note)
        if findings:
            source_names = {data.id: data.name for data in work.datasets}
            left, right = st.columns([1.65, 1], gap="medium")
            with left:
                section("Top 3 priority findings")
                for finding in findings[:3]:
                    finding_card(finding, source_names[finding.evidence.dataset_id], open_finding,
                                 show_interpretation=True)
                st.button("View all findings", on_click=go, args=("Audit Findings",))
            with right:
                section("What to do next")
                st.caption("Prioritized actions, practical tests, and measures to watch.")
                for decision in action_plan(work):
                    finding = decision.finding
                    with st.container(border=True):
                        recommendation = finding.recommendation
                        st.html(f'<p class="signal-meta">Priority {decision.priority} · {escape(finding.severity)}</p>'
                                f'<p class="signal-card-title">{escape(recommendation.action)}</p>'
                                f'<p class="signal-copy"><strong>Test:</strong> {escape(recommendation.experiment)}</p>'
                                f'<p class="signal-meta">{escape(recommendation.metric)} · {escape(recommendation.evaluation)}</p>')
                        with st.expander("Supporting evidence & limits"):
                            st.text(decision.evidence)
                            st.text(recommendation.risk)
                            st.button("View supporting evidence", key=f"decision-{finding.id}",
                                      on_click=open_finding, args=(finding.id,))
                st.button("Open executive report", on_click=go, args=("Reports",), type="primary", width="stretch")
        else:
            left, center, right = st.columns(3)
            left.button("Review investigation steps", on_click=go, args=("Audit Findings",))
            if work.audience:
                center.button("Open audience feedback", on_click=go, args=("Audience Intelligence",))
            if work.competitor:
                right.button("Open competitor comparison", on_click=go, args=("Competitor Intelligence",))
    with st.expander("Dataset coverage", expanded=work is None):
        by_id = {item.id for item in work.datasets} if work else set()
        for data in state.datasets:
            designation = " · selected for audit" if data.id in by_id else ""
            st.text(f"{data.name} · {len(data.frame):,} usable rows · {coverage(data)}{designation}")
        st.button("Manage Data", on_click=go, args=("Data Workspace",))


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


with st.sidebar:
    st.html('<div class="brand-lockup"><div class="brand-mark" aria-hidden="true"><i></i><i></i><i></i><i></i></div>'
            '<div><div class="brand-name">SIGNAL</div><div class="brand-descriptor">Market intelligence</div></div></div>')
    if LIVE_ENABLED or is_hosted():
        workspace = st.selectbox(
            "Workspace", ("Market Intelligence", "CSV/Excel Audit"),
            index=0 if is_hosted() or os.getenv("SIGNAL_MARKET_HOME") == "1" or pilot_enabled() else 1, key="workspace_mode",
        )
    else:
        workspace = "CSV/Excel Audit"
    if not is_hosted() and not PUBLIC_DEMO and pilot_enabled() and st.button("Sign out"):
        st.session_state.clear()
        st.logout()

if workspace == "Market Intelligence":
    from components.live_market import market_page

    ai_key, _, ai_sdk = ai_context()
    market_page(optional_ai if ai_key and ai_sdk else None, allow_live=LIVE_ENABLED,
                allow_storage=STORAGE_ENABLED)
    st.stop()

if pending := state.pop("pending_page", None):
    go(pending)
with st.sidebar:
    st.html('<div class="sidebar-label">Workspace</div>')
    destination = st.radio("Workspace navigation", PAGES, key="page", format_func=NAV_LABELS.get, label_visibility="collapsed")
    st.divider()
    ai_key, _, ai_sdk = ai_context()
    status = "Gemini configured" if ai_key and ai_sdk else "Local analysis"
    scope = "Synthetic workspace" if state.origin == "demo" else (
        f"{len(state.datasets)} imported dataset{'s' if len(state.datasets) != 1 else ''}" if state.datasets else "No sources loaded"
    )
    sidebar_status = st.empty()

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
sidebar_status.html(f'<div class="sidebar-foot"><i></i><strong>{escape(status)}</strong><br>{escape(scope)}</div>')
