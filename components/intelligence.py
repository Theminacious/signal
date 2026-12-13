"""Interactive content, competitor, and audience intelligence views."""

import streamlit as st

from components.downloads import session_download

from components.charts import content_chart, mix_chart
from components.data_workspace import dataset_select
from components.styles import page, section
from core.ai_review import audience_suggestions, content_suggestions, sample_text
from core.content import CATEGORIES, categorized, profile
from core.exports import csv_bytes
from core.intelligence import audience_profile, competitor_profiles
from core.metrics import DENOMINATORS


def content_page(state, invalidate, request=None, *, datasets=None):
    page("Content DNA", "See which content categories earn attention, and which ones are worth testing at higher volume.")
    focused = state.work.spec if state.work and state.work.spec.focused else None
    if focused:
        st.caption("This view uses the matching records in the active investigation.")
    eligible = [data for data in (state.datasets if datasets is None else datasets) if data.kind != "Audience comments"
                and (data.kind != "Campaign performance" or "post_id" in data.frame)
                and ({"caption", "category"} & set(data.frame) or data.id in state.overrides)]
    if not eligible:
        st.info("Map a caption or category field in a post-level dataset to unlock Content DNA.")
        return
    data = dataset_select(eligible, "Content source", "content_data")
    frame = categorized(data, state.overrides.get(data.id), state.ai_categories.get(data.id))
    denominators = [column for column in DENOMINATORS if column in frame]
    columns = st.columns(2)
    denominator = columns[0].selectbox("Engagement rate denominator", denominators or ["Unavailable"])
    summary = profile(frame, denominator)
    if summary.empty:
        st.info("This source has no usable categorized records.")
        return
    if focused and focused.metrics:
        labels = {"interactions": "engagement", "reach": "reach", "shares": "shares", "saves": "saves"}
        permitted = {labels[field] for field in focused.metrics if field in labels}
        columns_to_keep = ["Category", "Rows"] + [
            column for column in summary if any(
                column.casefold() in {f"median {label}", f"{label} rows"} for label in permitted
            )
        ]
        if "interactions" in focused.metrics:
            columns_to_keep.extend(column for column in summary if column.startswith("Rate ") or column == "Test opportunity")
        summary = summary[columns_to_keep]
    supported = [column for column in summary if column.startswith("Median ") and summary[column].notna().any()]
    if supported:
        metric = columns[1].selectbox("Portfolio metric", supported)
        section("Content portfolio")
        content_chart(summary, metric)
    selected = summary["Category"].tolist()
    if "Test opportunity" in summary and summary["Test opportunity"].any():
        st.success("Lower-volume categories worth testing · " + ", ".join(summary.loc[summary["Test opportunity"], "Category"]))
    config = {column: st.column_config.NumberColumn(format="percent") for column in summary if column.startswith("Rate by ")}
    st.dataframe(summary, width="stretch", hide_index=True, column_config=config)
    st.caption("Test opportunities require at least five measured posts and 80% category coverage, below-median "
               "output, and median engagement at least 20% above the eligible category median.")
    if denominators:
        st.caption(f"Rate uses sum of measured engagement ÷ sum of {denominator} on matched rows with positive denominators.")
    section("Source examples and classification")
    category = st.selectbox("Content category", selected)
    examples = frame[frame["category"].eq(category)]
    example_fields = [field for field in ("date", "format", "caption", "interactions", "category", "category_source") if field in frame]
    target = focused.metrics[0] if focused and focused.metrics else "interactions"
    if target not in example_fields and target in examples:
        example_fields.append(target)
    if focused and focused.metrics and "interactions" not in focused.metrics and "interactions" in example_fields:
        example_fields.remove("interactions")
    if target in examples and examples[target].notna().any():
        high, low = st.tabs(["Higher-performing examples", "Lower-performing examples"])
        for tab, ascending in ((high, False), (low, True)):
            with tab:
                subset = examples.dropna(subset=[target]).sort_values(
                    target, ascending=ascending, kind="stable"
                )
                st.dataframe(subset[example_fields].head(12).reset_index(), width="stretch", hide_index=True)
    else:
        st.dataframe(examples[example_fields].head(12).reset_index(), width="stretch", hide_index=True)
    with st.form(f"edit-content-{data.id}"):
        number = st.number_input("Source row number", min_value=int(frame.index.min()),
                                 max_value=int(frame.index.max()), value=int(examples.index.min()), step=1)
        new = st.selectbox("Set category", ["", *dict.fromkeys([*CATEGORIES, *selected])])
        custom = st.text_input("Or type a custom category", max_chars=100)
        if st.form_submit_button("Save category", type="primary"):
            label = custom.strip() or new
            if int(number) not in frame.index or not label:
                st.error("Enter a usable source row and choose or type a category.")
            else:
                state.overrides.setdefault(data.id, {})[int(number)] = label
                invalidate()
                state.content_flash = "Classification saved. Run a fresh investigation to include the change."
                st.rerun()
    if flash := state.pop("content_flash", None):
        st.success(flash)
    if request and "caption" in frame:
        sample = sample_text(frame.loc[frame["category_source"].eq("Unclassified"), "caption"])
        if sample:
            with st.expander("Optional Gemini category suggestions"):
                st.caption("Review the exact caption sample below before sharing it with Google. "
                           "Common identifying patterns are masked. Source labels and manual edits take precedence.")
                st.dataframe(sample, width="stretch", hide_index=True)
                consent = st.checkbox(f"Allow Google to receive these {len(sample)} caption excerpts",
                                      key=f"consent-captions-{data.id}")
                if st.button("Classify this sample", disabled=not consent, key=f"classify-{data.id}"):
                    with st.spinner("Reviewing the disclosed caption sample…"):
                        suggestions, note = content_suggestions(sample, request)
                    if note:
                        st.info(note)
                    elif not suggestions:
                        st.info("The sample returned no additional category labels.")
                    else:
                        state.ai_categories.setdefault(data.id, {}).update(suggestions)
                        invalidate()
                        state.content_flash = f"Added {len(suggestions)} Gemini sample labels. Review or correct them below."
                        st.rerun()


def competitor_page(state, *, datasets=None):
    page("Competitor intelligence", "Compare uploaded competitor strategies on shared platforms and compatible measurements.")
    focused = state.work.spec if state.work and state.work.spec.focused else None
    datasets = state.datasets if datasets is None else datasets
    if focused:
        st.caption("This view uses the matching records in the active investigation.")
    own = [data for data in datasets if data.kind in ("Brand performance", "Campaign performance", "General marketing data")
           and (data.kind != "Campaign performance" or "post_id" in data.frame)]
    peers = [data for data in datasets if data.kind == "Competitor performance"]
    if not own or not peers:
        if focused and any(data.kind == "Competitor performance" for data in state.datasets):
            st.info("No brand and competitor records match the active focused investigation. Run a broader investigation or full audit to compare competitors.")
        else:
            st.info("Add a brand performance source and a competitor performance source in the Data Workspace.")
        return
    left, right = st.columns(2)
    with left:
        brand = dataset_select(own, "Your performance source", "brand_data")
    with right:
        competitor = dataset_select(peers, "Competitor source", "peer_data")
    compatible = st.checkbox("Both exports measure the public engagement metrics using matching definitions",
                             value=state.origin == "demo", key=f"peer-compat-{state.origin}")
    summary, mix = competitor_profiles(brand, competitor, comparable=compatible, requested=focused.metrics if focused else ())
    if summary.empty:
        st.info("No comparison matches this scope. Check shared platforms, dates and requested public metrics.")
        return
    platforms = sorted(summary["Platform"].unique())
    platform = st.selectbox("Shared platform", platforms, key="peer_platform")
    account_summary = summary[summary["Platform"].eq(platform)]
    section("Account comparison")
    st.dataframe(account_summary.dropna(axis=1, how="all"), width="stretch", hide_index=True)
    st.caption("Publishing frequency uses each account's observed date span. Engagement medians use shared UTC dates "
               "and require five measured posts and 80% coverage per account.")
    if compatible and "Metric comparison start" not in account_summary.dropna(axis=1, how="all"):
        st.info("Performance medians need overlapping dates and at least 80% valid date coverage in each account.")
    if mix.empty:
        return
    mix = mix[mix["Platform"].eq(platform)]
    if mix.empty:
        return
    dimension = st.selectbox("Compare content mix by", sorted(mix["Dimension"].unique()), key="peer_dimension")
    selected = mix[mix["Dimension"].eq(dimension)]
    if dimension != "Campaign" and selected["Value"].nunique() <= 12:
        mix_chart(selected)
    st.dataframe(selected, width="stretch", hide_index=True,
                 column_config={"Share of rows": st.column_config.NumberColumn(format="percent")})
    if dimension != "Campaign":
        brand_mix = selected[selected["Dataset"].eq(brand.name)]
        peer_mix = selected[selected["Dataset"].eq(competitor.name)]
        if len(brand_mix) and len(peer_mix):
            standout = peer_mix.sort_values("Share of rows", ascending=False).iloc[0]
            own_count = int(brand_mix.loc[brand_mix["Value"].eq(standout["Value"]), "Rows"].sum())
            own_total = int(account_summary.loc[account_summary["Dataset"].eq(brand.name), "Rows"].sum())
            share = own_count / own_total if own_total else 0
            if standout["Rows"] >= 5 and own_total >= 5 and standout["Share of rows"] - share >= .15:
                section("Opportunity to test")
                st.text(f"{standout['Value']} represented {standout['Share of rows']:.0%} of {standout['Account']}'s "
                        f"published rows and {share:.0%} of yours. Test one matched concept and measure your own results.")


def audience_page(state, request=None, *, datasets=None):
    page("Audience intelligence", "Turn recurring questions, product feedback, and support concerns into actions.")
    if state.work and state.work.spec.focused:
        st.caption("This view uses the matching records in the active investigation.")
    datasets = [data for data in (state.datasets if datasets is None else datasets) if data.kind == "Audience comments"]
    if not datasets:
        if state.work and state.work.spec.focused and any(data.kind == "Audience comments" for data in state.datasets):
            st.info("The active focused investigation excludes audience comments. Run an investigation with Audience themes or a full audit to review comments.")
        else:
            st.info("Import audience comments, assign the Audience comments type, and map the text field.")
        return
    data = dataset_select(datasets, "Audience source", "audience_data")
    profile_ = audience_profile(data)
    if profile_.records.empty:
        st.info("Map a nonempty audience comment field to read themes.")
        return
    st.caption(f"{profile_.records['Source row'].nunique():,} comments reviewed. Keyword themes can overlap. "
               "Sentiment and intent cues are directional. Common email addresses, phone numbers, handles, and links are redacted here.")
    section("Conversation-to-action")
    st.dataframe(profile_.counts, width="stretch", hide_index=True,
                 column_config={"Suggested action": st.column_config.TextColumn(width="large")})
    section("Representative comments")
    columns = st.columns(2)
    theme = columns[0].selectbox("Theme", profile_.counts["Theme"].tolist())
    intent = columns[1].selectbox("Intent cue", ["All", "Question", "Complaint cue", "Feature request", "Positive feedback cue"])
    rows = profile_.records[profile_.records["Theme"].eq(theme)]
    if intent != "All":
        rows = rows[rows["Intent"].str.contains(intent, regex=False)]
    st.dataframe(rows.head(100), width="stretch", hide_index=True,
                 column_config={"Comment": st.column_config.TextColumn(width="large")})
    session_download("Download selected comments CSV", lambda: csv_bytes(rows), "signal-comment-themes.csv", "text/csv",
                       key="audience-export", disabled=rows.empty)
    if request:
        sample = sample_text(rows.drop_duplicates("Source row").set_index("Source row")["Comment"])
        with st.expander("Optional Gemini theme review"):
            st.caption("Review the exact redacted comment excerpts before sharing them with Google. "
                       "Sample labels are separate from the full dataset counts.")
            if sample:
                st.dataframe(sample, width="stretch", hide_index=True)
                consent = st.checkbox(f"Allow Google to receive these {len(sample)} comment excerpts",
                                      key=f"consent-comments-{data.id}")
                if st.button("Review this comment sample", disabled=not consent, key=f"review-{data.id}"):
                    with st.spinner("Reviewing the disclosed comment sample…"):
                        reviewed, note = audience_suggestions(sample, request)
                    if note:
                        st.info(note)
                    else:
                        state.ai_audience[data.id] = reviewed
            reviewed = state.ai_audience.get(data.id)
            if reviewed is not None and not reviewed.empty:
                summary = (reviewed.groupby("Theme")["Source row"].nunique()
                           .rename("Sample comments").reset_index().sort_values("Sample comments", ascending=False))
                st.caption(f"Gemini-labeled themes across {reviewed['Source row'].nunique()} reviewed comments.")
                st.dataframe(summary, width="stretch", hide_index=True)
                st.dataframe(reviewed, width="stretch", hide_index=True)
