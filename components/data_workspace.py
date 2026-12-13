"""File import, explicit schema corrections, validation, and normalized previews."""

import pandas as pd
import streamlit as st

from components.styles import copy, page, section, stat
from core.dates import DATE_MODES, parse_dates
from core.importer import MAX_BATCH_ROWS, MAX_SOURCES, read_batch
from core.metrics import DENOMINATORS, engagement_rate, overview_metrics
from core.models import KINDS
from core.schema import ALIASES, detect_mapping, prepare, text_value

LABELS = {
    "post_id": "Post ID", "date": "Publishing date / timestamp", "reported_rate": "Source engagement rate",
    "comment_text": "Audience comment text", "engagement": "Reported engagement total",
}


def dataset_select(datasets, label, key):
    data = {dataset.id: dataset for dataset in datasets}
    counts = pd.Series([item.name for item in datasets]).value_counts()
    return data[st.selectbox(
        label, list(data), key=key,
        format_func=lambda value: data[value].name if counts[data[value].name] == 1 else f"{data[value].name} · {value[:6]}",
    )]


def coverage(data):
    if "date" not in data.frame:
        return "No mapped dates"
    dates = data.frame["date"].dropna()
    return f"{dates.min():%d %b %Y} – {dates.max():%d %b %Y}" if len(dates) else "No valid dates"


def quality(data):
    cols = st.columns(3)
    with cols[0]:
        stat("Imported records", f"{len(data.source.raw):,}", "Original source rows")
    with cols[1]:
        stat("Usable records", f"{len(data.frame):,}", "After exact and scoped ID deduplication")
    with cols[2]:
        stat("Mapped fields", len(data.mapping), data.kind)
    st.caption(f"Date coverage · {coverage(data)} (UTC)")
    if data.dates_need_confirmation:
        st.warning("This source needs date confirmation. Review Date interpretation here or directly in Ask SIGNAL before auditing it.")
    if data.issues:
        section("Quality checks")
        for issue in data.issues:
            with st.expander(issue.name):
                st.text(issue.detail)
                st.text(issue.correction)
    else:
        st.success("The configured data quality checks found no issues.")
    if data.kind == "Audience comments":
        st.caption("Available analysis · comment themes, intent cues, and representative source comments"
                   if "comment_text" in data.frame and data.frame["comment_text"].notna().any()
                   else "Map a nonempty audience comment field to analyze themes.")
        return
    metrics = overview_metrics(data.frame)
    section("Available measurements")
    if metrics.empty:
        st.info("Map reach, impressions, or engagement counts to start a performance investigation.")
        return
    st.caption(f"Engagement definition · {data.interactions}. Totals exclude unavailable measurements. "
               "Summed post reach can count the same account across different posts.")
    st.dataframe(metrics, width="stretch", hide_index=True,
                 column_config={"Coverage": st.column_config.NumberColumn(format="percent")})
    rates = []
    for field in DENOMINATORS:
        rate, n = engagement_rate(data.frame, field)
        if rate is not None:
            rates.append({"Denominator": field, "Calculated rate": rate, "Matched rows": n})
    if rates:
        st.dataframe(pd.DataFrame(rates), width="stretch", hide_index=True,
                     column_config={"Calculated rate": st.column_config.NumberColumn(format="percent")})
        st.caption("Rate = sum of engagement ÷ sum of the named denominator on the same rows with positive denominators. "
                   "Follower counts are per-post snapshots.")


def date_interpretation_controls(data, state, invalidate, *, prefix=""):
    column = data.mapping.get("date")
    if not column:
        return
    section("Date interpretation")
    version = state.mapping_versions.get(data.id, 0)
    mode = st.selectbox(
        "Date format", list(DATE_MODES), index=list(DATE_MODES).index(data.date_mode),
        format_func=DATE_MODES.get, key=f"{prefix}date-mode-{data.id}-{version}",
    )
    originals = data.source.raw[column]
    values = originals.map(text_value).astype("string")
    parsed = parse_dates(originals, values, mode, epoch=data.source.excel_epoch)
    preview = pd.DataFrame({
        "Original value": originals.astype("string"), "Parsed value (UTC)": parsed.values.astype("string"),
        "Ambiguous numeric date": parsed.ambiguous,
    })
    preview = pd.concat([preview[parsed.ambiguous].head(8), preview[~parsed.ambiguous].head(8)])
    st.caption(f"{column} · ambiguous rows appear first in this preview. Blank parsed values are excluded.")
    st.dataframe(preview.reset_index(), width="stretch", hide_index=True)
    count = int(parsed.ambiguous.sum())
    confirmed = False
    if count:
        st.warning(f"{count:,} numeric date values can be read in both orders.")
        message = ("I confirm this date order for the ambiguous rows" if mode in ("day_first", "month_first")
                   else "I confirm exclusion of ambiguous rows from date-based calculations")
        confirmed = st.checkbox(message, key=f"{prefix}confirm-dates-{data.id}-{version}-{mode}")
    if st.button("Save date interpretation", disabled=bool(count and not confirmed),
                 key=f"{prefix}save-dates-{data.id}"):
        updated = prepare(data.source, data.mapping, data.kind, date_mode=mode, confirm_dates=confirmed)
        state.datasets = [updated if item.id == data.id else item for item in state.datasets]
        state.mapping_versions[data.id] = version + 1
        invalidate()
        state.data_flash = ("Date interpretation saved.", [])
        st.rerun()


def data_page(state, invalidate, go, *, public_demo=False):
    page("Manage Data", "Import CSV or Excel files, confirm detected fields and dates, and resolve data quality issues before auditing.")
    if public_demo:
        st.info("This public workspace uses the bundled synthetic datasets. Private file uploads are disabled.")
    else:
        with st.container(border=True):
            section("Import data")
            uploads = st.file_uploader("CSV and Excel files", type=["csv", "xlsx"], accept_multiple_files=True,
                                       key=f"upload-{state.upload_version}",
                                       help="Up to 12 files per import. Each Excel worksheet becomes a separate dataset.")
            st.caption("12 MB per file · 30 MB per batch · 100,000 source rows per workspace")
            if state.origin == "demo":
                copy("Importing your files starts a workspace with your own data.")
            if st.button("Import files", type="primary", disabled=not uploads):
                with st.spinner("Inspecting files and detecting fields…"):
                    sources, errors = read_batch([(entry.name, entry.getvalue()) for entry in uploads])
                    if sources:
                        current = state.datasets if state.origin == "upload" else []
                        existing = {item.id for item in current}
                        new = [prepare(source) for source in sources if source.id not in existing]
                        total = sum(len(item.source.raw) for item in [*current, *new])
                        if total > MAX_BATCH_ROWS or len(current) + len(new) > MAX_SOURCES:
                            errors.append("This import exceeds 100,000 rows or 24 datasets across the workspace. Remove a source and retry.")
                        elif new:
                            if state.origin != "upload":
                                state.overrides = {}
                                state.ai_categories = {}
                                state.ai_audience = {}
                            state.datasets = [*current, *new]
                            state.origin = "upload"
                            state.upload_version += 1
                            invalidate()
                            state.data_flash = (f"Imported {len(new)} dataset(s).", errors)
                            st.rerun()
                        elif not errors:
                            st.info("These sources are already in your workspace.")
                    for error in errors:
                        st.error(error)
    if message := state.pop("data_flash", None):
        st.success(message[0])
        for error in message[1]:
            st.error(error)
    if not state.datasets:
        return
    section(f"Sources · {len(state.datasets)}")
    data = dataset_select(state.datasets, "Dataset or worksheet", "data_source")
    col_a, col_b = st.columns([.68, .32])
    col_a.caption("Changes to data mappings and source selections require a fresh audit.")
    if col_b.button("Remove selected source", key=f"remove-{data.id}"):
        state.datasets = [item for item in state.datasets if item.id != data.id]
        state.overrides.pop(data.id, None)
        state.ai_categories.pop(data.id, None)
        state.ai_audience.pop(data.id, None)
        if not state.datasets:
            state.origin = None
        invalidate()
        st.rerun()
    quality_tab, mapping_tab, preview_tab = st.tabs(["Data quality", "Column mapping", "Source preview"])
    with quality_tab:
        quality(data)
    with mapping_tab:
        detected = detect_mapping(data.source.raw.columns)
        options = [None, *data.source.raw.columns]
        version = state.mapping_versions.get(data.id, 0)
        with st.form(f"mapping-{data.id}-{version}"):
            kind = st.selectbox("Dataset type", KINDS, index=KINDS.index(data.kind))
            st.caption("Map each source column once. Choose Unmapped for fields absent from this export.")
            group_a, group_b, group_c = st.columns(3)
            columns = [group_a, group_b, group_c]
            mapping = {}
            for position, field in enumerate(ALIASES):
                label = LABELS.get(field, field.replace("_", " ").capitalize())
                selected = columns[position % 3].selectbox(
                    label, options, index=options.index(data.mapping.get(field)),
                    format_func=lambda entry: "Unmapped" if entry is None else str(entry),
                    help=f"Detected source field: {detected[field]}" if field in detected else None,
                    key=f"map-{data.id}-{version}-{field}",
                )
                if selected is not None:
                    mapping[field] = selected
            if st.form_submit_button("Save column mapping", type="primary"):
                try:
                    same_date = mapping.get("date") == data.mapping.get("date")
                    updated = prepare(
                        data.source, mapping, kind, date_mode=data.date_mode if same_date else "auto",
                        confirm_dates=same_date and data.date_confirmed,
                    )
                except ValueError as error:
                    st.error(str(error))
                else:
                    state.datasets = [updated if item.id == data.id else item for item in state.datasets]
                    state.ai_categories.pop(data.id, None)
                    state.ai_audience.pop(data.id, None)
                    state.mapping_versions[data.id] = version + 1
                    invalidate()
                    state.data_flash = ("Column mapping saved.", [])
                    st.rerun()
        date_interpretation_controls(data, state, invalidate)
    with preview_tab:
        view = st.radio("Preview type", ["Original records", "Normalized fields"], horizontal=True)
        frame = data.source.raw if view == "Original records" else data.frame
        st.caption(f"First {min(len(frame), 150)} rows. Source row numbers match the original CSV or workbook sheet.")
        st.dataframe(frame.head(150).reset_index().astype("string"), width="stretch", hide_index=True)
    st.button("Ask SIGNAL", on_click=go, args=("New Investigation",))
