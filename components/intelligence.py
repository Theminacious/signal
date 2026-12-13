"""Interactive content, competitor, and audience intelligence views."""

import pandas as pd
import streamlit as st

from components.downloads import session_download

from components.charts import audience_theme_chart, competitor_bar_chart, content_chart, mix_chart
from components.data_workspace import dataset_select
from components.styles import page, section, stat
from core.ai_review import audience_suggestions, content_suggestions, sample_text
from core.content import CATEGORIES, categorized, profile
from core.exports import csv_bytes
from core.intelligence import audience_profile, competitor_profiles
from core.metrics import DENOMINATORS


def content_page(state, invalidate, request=None, *, datasets=None):
    page("Content Performance", "See which content topics perform best and which lower-volume topics are worth scaling.")
    focused = state.work.spec if state.work and state.work.spec.focused else None
    if focused:
        st.caption("Showing only the posts matching your active question.")
    eligible = [data for data in (state.datasets if datasets is None else datasets) if data.kind != "Audience comments"
                and (data.kind != "Campaign performance" or "post_id" in data.frame)
                and ({"caption", "category"} & set(data.frame) or data.id in state.overrides)]
    if not eligible:
        st.info("Map a caption or category field in Manage Data to unlock Content Performance.")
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
    metric = columns[1].selectbox("Comparison metric", supported) if supported else None

    # Present strongest content opportunities before the chart and table.
    section("Strongest content opportunities")
    opportunities = summary[summary["Test opportunity"]] if "Test opportunity" in summary else summary.iloc[0:0]
    if not opportunities.empty:
        for _, opp in opportunities.iterrows():
            med_col = metric or ("Median engagement" if "Median engagement" in summary else None)
            score = f" · {opp[med_col]:,.0f} {med_col.lower()}" if med_col and pd.notna(opp[med_col]) else ""
            st.success(f"Scale opportunity · **{opp['Category']}** ({int(opp['Rows'])} posts published{score}) — high typical performance at lower volume.")
    if metric:
        qualified = summary[(summary["Rows"] >= 5) & summary[metric].notna() & summary["Category"].ne("Other")]
        leader = (qualified if not qualified.empty else summary.dropna(subset=[metric])).sort_values(metric, ascending=False).iloc[0]
        overall_med = summary[metric].median()
        c_left, c_right, c_third = st.columns(3)
        with c_left:
            stat("Top category", leader["Category"], f"{int(leader['Rows'])} posts published")
        with c_right:
            stat(f"Leader {metric.lower()}", f"{leader[metric]:,.0f}", f"Overall category median: {overall_med:,.0f}")
        with c_third:
            stat("Categories compared", f"{len(summary):,}", f"{int(summary['Rows'].sum()):,} total posts")

    if supported and metric:
        section("Volume vs. performance")
        st.caption(f"Each bubble is a content topic. Further right = more posts published; higher up = stronger {metric.lower()}.")
        content_chart(summary, metric)

    selected = summary["Category"].tolist()
    display = summary.rename(columns={
        "Rows": "Posts published",
        **{col: col.replace(" rows", " posts") for col in summary.columns if col.endswith(" rows")},
    })
    config = {column: st.column_config.NumberColumn(format="percent") for column in display if column.startswith("Rate by ")}
    st.dataframe(display, width="stretch", hide_index=True, column_config=config)
    st.caption("Scale opportunities require at least five measured posts, 80% coverage, below-median publishing volume, "
               "and median engagement at least 20% above the eligible category median.")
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
    page("Competitors", "Compare your posting cadence, content mix, and compatible engagement against competitors on shared platforms.")
    focused = state.work.spec if state.work and state.work.spec.focused else None
    datasets = state.datasets if datasets is None else datasets
    if focused:
        st.caption("Showing only the posts matching your active question.")
    own = [data for data in datasets if data.kind in ("Brand performance", "Campaign performance", "General marketing data")
           and (data.kind != "Campaign performance" or "post_id" in data.frame)]
    peers = [data for data in datasets if data.kind == "Competitor performance"]
    if not own or not peers:
        if focused and any(data.kind == "Competitor performance" for data in state.datasets):
            st.info("No brand and competitor records match the active focused investigation. Run a broader investigation or full audit to compare competitors.")
        else:
            st.info("Add a brand performance source and a competitor performance source in Manage Data.")
        return
    left, right = st.columns(2)
    with left:
        brand = dataset_select(own, "Your performance source", "brand_data")
    with right:
        competitor = dataset_select(peers, "Competitor source", "peer_data")
    compatible = st.checkbox("Both exports measure public engagement metrics using matching definitions",
                             value=state.origin == "demo", key=f"peer-compat-{state.origin}")
    summary, mix = competitor_profiles(brand, competitor, comparable=compatible, requested=focused.metrics if focused else ())
    if summary.empty:
        st.info("No comparison matches this scope. Check shared platforms, overlapping dates, and requested public metrics.")
        return
    platforms = sorted(summary["Platform"].unique())
    platform = st.selectbox("Shared platform", platforms, key="peer_platform")
    account_summary = summary[summary["Platform"].eq(platform)].dropna(axis=1, how="all")

    # Concise competitive summary before detailed charts and tables.
    section(f"{platform} competitive summary")
    cadence = account_summary.dropna(subset=["Dated rows per week"]).sort_values("Dated rows per week", ascending=False)
    median_cols = [
        col for col in account_summary.columns if col.startswith("Median ")
        and account_summary.loc[account_summary[col].notna(), "Account"].nunique() >= 2
    ]
    preferred_metric = next((col for col in ("Median interactions", *median_cols) if col in median_cols), None)
    summary_cols = st.columns(3 if preferred_metric else 2)
    if not cadence.empty:
        top_cadence = cadence.iloc[0]
        with summary_cols[0]:
            stat("Most active account", str(top_cadence["Account"]),
                 f"{top_cadence['Dated rows per week']:.1f} posts/week · {int(top_cadence['Rows'])} total posts")
    if preferred_metric:
        ranked = account_summary.dropna(subset=[preferred_metric]).sort_values(preferred_metric, ascending=False)
        top_eng, low_eng = ranked.iloc[0], ranked.iloc[-1]
        gap = (top_eng[preferred_metric] - low_eng[preferred_metric]) / top_eng[preferred_metric] if top_eng[preferred_metric] > 0 else 0
        with summary_cols[1]:
            stat(f"Highest {preferred_metric.lower()}", str(top_eng["Account"]),
                 f"{top_eng[preferred_metric]:,.1f} vs {low_eng[preferred_metric]:,.1f} ({gap:.0%} gap on shared dates)")
    else:
        with summary_cols[1]:
            stat("Engagement comparison", "Withheld", "Needs matching definitions, shared dates, 80% coverage, and 2 eligible accounts")

    if not mix.empty:
        plat_mix = mix[mix["Platform"].eq(platform)]
        brand_fmt = plat_mix[(plat_mix["Dataset"] == brand.name) & (plat_mix["Dimension"] == "Format")]
        peer_fmt = plat_mix[(plat_mix["Dataset"] == competitor.name) & (plat_mix["Dimension"] == "Format")]
        if not peer_fmt.empty and not brand_fmt.empty and len(summary_cols) == 3:
            top_peer_fmt = peer_fmt.sort_values("Share of rows", ascending=False).iloc[0]
            own_share = float(brand_fmt.loc[brand_fmt["Value"] == top_peer_fmt["Value"], "Share of rows"].sum())
            with summary_cols[2]:
                stat("Top competitor format", str(top_peer_fmt["Value"]),
                     f"{top_peer_fmt['Share of rows']:.0%} for {top_peer_fmt['Account']} vs {own_share:.0%} for you")

    if compatible and "Metric comparison start" not in account_summary:
        st.info("Engagement medians are withheld because accounts need overlapping dates and at least 80% valid date coverage.")

    # Visual comparisons before detailed tables.
    chart_cols = st.columns(2 if preferred_metric else 1)
    if preferred_metric:
        with chart_cols[0]:
            section(f"{preferred_metric} (shared dates)")
            competitor_bar_chart(account_summary, preferred_metric, preferred_metric, f"peer-eng-{platform}")
    with chart_cols[1 if preferred_metric else 0]:
        section("Posting frequency (posts per week)")
        competitor_bar_chart(account_summary, "Dated rows per week", "Posts per week", f"peer-freq-{platform}")

    section("Account comparison")
    display_summary = account_summary.rename(columns={"Rows": "Posts published", "Dated rows per week": "Posts per week"})
    st.dataframe(display_summary, width="stretch", hide_index=True)
    st.caption("Posts per week uses each account's observed date span. Engagement medians use shared UTC dates "
               "and require at least five measured posts and 80% coverage per account.")
    if mix.empty:
        return
    mix = mix[mix["Platform"].eq(platform)]
    if mix.empty:
        return
    dimension = st.selectbox("Compare content mix by", sorted(mix["Dimension"].unique()), key="peer_dimension")
    selected = mix[mix["Dimension"].eq(dimension)]
    if dimension != "Campaign" and selected["Value"].nunique() <= 12:
        mix_chart(selected)
    st.dataframe(selected.rename(columns={"Rows": "Posts published", "Share of rows": "Share of posts"}),
                 width="stretch", hide_index=True,
                 column_config={"Share of posts": st.column_config.NumberColumn(format="percent")})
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
                        f"published posts and {share:.0%} of yours. Test one matched concept and measure your own results.")


def audience_page(state, request=None, *, datasets=None):
    page("Audience Feedback", "See what customers ask, praise, or complain about most—and what to do next.")
    if state.work and state.work.spec.focused:
        st.caption("Showing only the records matching your active question.")
    datasets = [data for data in (state.datasets if datasets is None else datasets) if data.kind == "Audience comments"]
    if not datasets:
        if state.work and state.work.spec.focused and any(data.kind == "Audience comments" for data in state.datasets):
            st.info("The active focused investigation excludes audience comments. Run an investigation with Audience themes or a full audit to review comments.")
        else:
            st.info("Import audience comments, assign the Audience comments type, and map the text field in Manage Data.")
        return
    data = dataset_select(datasets, "Audience source", "audience_data")
    profile_ = audience_profile(data)
    if profile_.records.empty:
        st.info("Map a nonempty audience comment field to read themes.")
        return

    total_comments = int(profile_.records["Source row"].nunique())
    top_theme = profile_.counts.iloc[0]
    col_a, col_b, col_c = st.columns(3)
    with col_a:
        stat("Comments analyzed", f"{total_comments:,}", "Unique audience rows")
    with col_b:
        stat("Top recurring theme", str(top_theme["Theme"]), f"{int(top_theme['Comments']):,} matching comments")
    with col_c:
        stat("Themes detected", f"{len(profile_.counts):,}", "Overlapping keyword topics")

    st.success(f"**Top priority action ({top_theme['Theme']}):** {top_theme['Suggested action']}")
    st.caption("Note: Themes can overlap—a single comment may appear under multiple topics. "
               "Common email addresses, phone numbers, handles, and links are automatically redacted.")

    section("Recurring themes")
    audience_theme_chart(profile_.counts)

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
