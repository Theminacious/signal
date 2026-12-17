"""Private, session-bound live intelligence views."""

import json
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from time import monotonic
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components.downloads import session_download
from components.market_design import header, heading, styles
from components.market_views import campaigns_view, content_explorer, post_cards, products_view, quantity
from components.market_strategy import (
    analysis_for_run, executive_text, ideas_studio, opportunity_cards,
    show_changes, strategic_analyst, strategy_profiles,
)
from core.exports import csv_bytes
from live_data import ProviderError, Selection, username_from_url
from live_data.config import configured_provider
from live_data.hosted import hosted_access, is_hosted, meta_configuration_status
from live_data.history import delete_runs, read_runs, restore_run, save_run
from live_data.market import (
    benchmark, collect_market, engagement_patterns,
)
from live_data.workspace import FEEDBACK_TOPICS, PERIODS, PRESETS, Preferences, pilot_enabled, profile_url, workspace_store
from reports.generator import Report, ReportChart, ReportTable, Section, to_pdf


_PALETTE = ("#156650", "#315f99", "#795c9f", "#956422", "#426f78", "#8f5364")
_COVERAGE = {
    "feed_exhausted": "Date window checked",
    "boundary_observed": "Start date reached",
    "incomplete": "Window incomplete",
    "latest_posts": "Recent post sample",
}


def _freshness(run):
    observed = max(profile.collected_at for profile in run.snapshots)
    return datetime.fromisoformat(observed).astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y · %I:%M %p IST")


def _label(profile):
    return profile.display_name or f"@{profile.username}"


def _comparison_chart(table, columns, colors, labels, percent=False):
    figure = go.Figure()
    for column, name in zip(columns, ("Median", "Mean")):
        measured = table.dropna(subset=[column])
        points = measured.Brand.map(colors)
        figure.add_bar(
            x=measured[column], y=measured.Brand, name=name, orientation="h",
            marker_color=points.tolist(), opacity=1 if name == "Median" else .45,
            hovertemplate="%{x:,.2f}" + ("%" if percent else "") + " · " + name + "<extra></extra>",
        )
    figure.update_layout(
        height=max(185, len(table) * 52 + 85), barmode="group", margin=dict(l=5, r=20, t=6, b=12),
        legend=dict(orientation="h", y=1.15), xaxis=dict(ticksuffix="%" if percent else ""),
        yaxis=dict(autorange="reversed", tickmode="array", tickvals=table.Brand.tolist(),
                   ticktext=[labels[brand] for brand in table.Brand]),
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def _period(run):
    if run.selection.start:
        return f"{run.selection.start:%d %b}–{run.selection.end:%d %b %Y}"
    return f"Up to {run.selection.limit} recent posts per brand"


def _overview(run, posts, labels, table, strategy, analysis_seconds):
    heading("Market Pulse", "The market activity, standout posts and experiments worth discussing today.")
    measured = posts.dropna(subset=["interactions"])
    primary = table.loc[table.Brand.eq(run.profiles[0])]
    kpis = st.columns(4)
    kpis[0].metric("Brands analyzed", f"{len(run.snapshots)} of {len(run.profiles)}", border=True)
    kpis[1].metric("Posts analyzed", f"{len(posts):,}", border=True)
    kpis[2].metric("Public interactions", quantity(measured.interactions.sum() if len(measured) else None), border=True)
    kpis[3].metric("Your median per post", quantity(primary["Median interactions"].iloc[0] if len(primary) else None),
                   border=True)
    coverage = Counter(_COVERAGE[profile.coverage.date_status] for profile in run.snapshots if profile.coverage)
    if coverage:
        st.caption("Coverage · " + "  /  ".join(f"{label} {count}" for label, count in coverage.items())
                   + " · Sample boundaries do not guarantee complete calendar coverage.")
    st.subheader("What you need to know today")
    highlights = []
    biggest = measured.nlargest(1, "interactions")
    if len(biggest):
        top = next(biggest.itertuples())
        highlights.append((
            f"{labels[top.brand]} has the most engaging sampled post",
            f"The post recorded {quantity(top.interactions)} public interactions. "
            "This is a single-post result, and age and promotion can affect comparisons.", top.permalink,
        ))
    if strategy.products:
        item = strategy.products[0]
        highlights.append((
            f"{labels[item.brands[0]]} is emphasizing {item.label}",
            f"The product appeared in {item.sample_size} sampled posts. This is a caption-based count.",
            item.links[0] if item.links else None,
        ))
    if strategy.campaigns:
        item = strategy.campaigns[0]
        highlights.append((
            f"{item.label} stands out as a recurring campaign signal",
            f"{labels[item.brands[0]]} has {item.sample_size} related posts. "
            f"The median was {quantity(item.metrics['median'])} public interactions.", item.links[0] if item.links else None,
        ))
    if strategy.gaps:
        item = strategy.gaps[0]
        highlights.append((
            f"Test {item.finding.label.lower()} against your current approach",
            "The strongest observed gap passed the shared-date and minimum-sample checks.",
            item.finding.links[0] if item.finding.links else None,
        ))
    if not highlights:
        st.info("This collection has no eligible evidence for a market highlight.")
    for title, text, link in highlights:
        with st.container(border=True):
            st.text(title)
            st.caption(text)
            if pd.notna(link):
                st.link_button("View evidence", link, key=f"pulse-{title}")

    st.subheader("Competitive leaderboard")
    ranking = st.selectbox("Rank by", ["Posts", "Median interactions", "Median follower rate (%)", "Followers"])
    coverage_lookup = {profile.username: _COVERAGE.get(profile.coverage.date_status, "Bounded sample")
                       if profile.coverage else "Bounded sample" for profile in run.snapshots}
    rows = table.sort_values(ranking, ascending=False).copy()
    rows["Coverage"] = rows.Brand.map(coverage_lookup)
    rows.Brand = rows.Brand.map(labels)
    st.dataframe(rows[["Brand", "Followers", "Posts", "Median interactions", "Median follower rate (%)", "Coverage"]],
                 hide_index=True, column_config={"Median follower rate (%)": st.column_config.NumberColumn(format="%.2f")})
    st.caption("Rankings describe the selected metric. Follower rates use current follower counts. Post ages can differ.")
    st.subheader("Competitor movements")
    for brand, info in strategy.brands.items():
        if brand == run.profiles[0]:
            continue
        groups = [item for item in strategy.campaigns if brand in item.brands]
        item = next(iter(info["products"] or tuple(groups) or info["themes"]), None)
        if item:
            st.text(f"{labels[brand]} · {item.label} · {item.sample_size} supporting posts")
            if item.links:
                st.link_button("Inspect movement", item.links[0], key=f"movement-{brand}")
    st.subheader("Recommended next actions")
    if not strategy.gaps:
        st.info("Collect a broader shared period to support comparative recommendations.")
    for item in strategy.gaps[:3]:
        with st.container(border=True):
            st.text(item.action)
            st.caption(f"{item.reason} {item.measurement}")
            if item.finding.links:
                st.link_button("Review the supporting post", item.finding.links[0], key=f"action-{item.finding.id}")
    st.subheader("Top-performing content")
    post_cards(measured.nlargest(3, "interactions"), labels)
    with st.expander("Full executive briefing and methodology"):
        st.markdown(executive_text(run, posts, strategy))
        st.caption(f"{run.requests} API requests · {run.seconds:.2f}s collection · {analysis_seconds:.2f}s analysis")
        rows = [{"Brand": labels[p.username], "Pages": p.coverage.pages if p.coverage else None,
                 "Stop reason": p.pagination_status, "Collected (UTC)": p.collected_at} for p in run.snapshots]
        st.dataframe(rows, hide_index=True)


def _report(run, table, posts, strategy=None, *, selected=None):
    from live_data.strategy import analyze

    strategy = strategy or analyze(run, posts)
    columns = ["Brand", "Followers", "Posts", "Public interactions", "Median interactions", "Median follower rate (%)"]
    values = table[columns].astype(object).where(table[columns].notna(), "—")
    chart_rows = table.dropna(subset=["Median interactions"])
    chart = ReportChart("Median public interactions per measured post",
                        tuple(zip(chart_rows.Brand, chart_rows["Median interactions"])))
    narrative = executive_text(run, posts, strategy).replace("**", "")
    sections = [Section("Competitive landscape", "Public interactions are likes plus comments on the same post. "
                        "Follower rates use the account’s current audience size.",
                        (ReportTable(tuple(columns), tuple(tuple(map(str, row))
                                                           for row in values.itertuples(index=False, name=None))),),
                        chart if len(chart_rows) else None)]
    for passage in narrative.split("### "):
        if passage:
            title, _, text = passage.partition("\n")
            if selected is None or title.strip() in {"Market in 60 seconds", "Evidence and limitations"} or (
                "Performance and recommendations" in selected
            ):
                sections.append(Section(title.strip(), text.strip()))
    for name, findings in (("Product intelligence", strategy.products), ("Campaign candidates", strategy.campaigns)):
        if selected is not None and "Product and campaign evidence" not in selected:
            continue
        rows = [
            (", ".join(f.brands), f.label, str(f.sample_size), str(f.metrics["median"]) if f.metrics["median"] is not None else "—", f.confidence)
            for f in findings[:10]
        ]
        if rows:
            sections.append(Section(name, "Caption-based observations and inferred groups. "
                                    "Post counts describe this sample.",
                                    (ReportTable(("Brand", "Signal", "Posts", "Median", "Confidence"), tuple(rows)),)))
            sections.append(Section(name + " source posts", "\n".join(
                f"{f.label} · {f.id} · {f.links[0]}" for f in findings[:10] if f.links
            )))
    coverage = run.export()["coverage"]
    sections.append(Section("Collection coverage", "\n".join(
        f"@{snapshot.username} · {len(snapshot.posts)} posts · "
        f"{coverage[snapshot.username]['first_post'] or '—'} to {coverage[snapshot.username]['last_post'] or '—'} · "
        f"{snapshot.pagination_status.replace('_', ' ')} · {coverage[snapshot.username]['missing']['views']} missing view counts"
        for snapshot in run.snapshots
    )))
    return to_pdf(Report("Instagram competitive intelligence", False, sections, market=True))


def _history():
    if not st.checkbox("Open local snapshot history"):
        return
    try:
        runs = read_runs()
    except ProviderError as error:
        st.warning(str(error))
        return
    profiles = [dict(username=profile["username"], followers=profile["followers_count"],
                     observed=profile["collected_at"])
                for run in runs for profile in run["snapshots"]]
    frame = pd.DataFrame(profiles, columns=["username", "followers", "observed"]).dropna()
    if len(frame):
        username = st.selectbox("Historical profile", sorted(frame.username.unique()))
        selected = frame[frame.username.eq(username)].copy()
        selected["observed"] = pd.to_datetime(selected.observed, utc=True)
        if len(selected) < 2:
            st.info("Insufficient follower history. Collect a second snapshot.")
        else:
            st.line_chart(selected, x="observed", y="followers")
            delta = int(selected.followers.iloc[-1] - selected.followers.iloc[-2])
            st.metric("Followers since prior snapshot", f"{delta:+,}")
        observed = [profile for run in runs for profile in run["snapshots"] if profile["username"] == username]
        if len(observed) >= 2:
            earlier, latest = observed[-2:]
            previous = {post["post_id"]: post for post in earlier["posts"]}
            changes, new = [], []
            for post in latest["posts"]:
                old = previous.get(post["post_id"])
                if old and all(row.get(metric) is not None for row in (post, old) for metric in ("likes", "comments_count")):
                    changes.append({
                        "Post": post["permalink"],
                        "Interaction change": post["likes"] + post["comments_count"] - old["likes"] - old["comments_count"],
                    })
                if post["published_at"] and datetime.fromisoformat(post["published_at"]) > datetime.fromisoformat(earlier["collected_at"]):
                    new.append({"Post": post["permalink"], "Published": post["published_at"]})
            st.caption("Changes use posts measured in both snapshots. New posts were published after the prior collection.")
            st.dataframe(changes)
            st.dataframe(new)
            def hashtags(profile):
                return Counter(tag.lower() for post in profile["posts"] for tag in (post["hashtags"] or []))

            old_tags, new_tags = hashtags(earlier), hashtags(latest)
            if old_tags or new_tags:
                st.caption("Hashtag appearances in the two collected samples. Sample windows may differ.")
                st.dataframe([
                    {"Hashtag": f"#{tag}", "Earlier": old_tags[tag], "Latest": new_tags[tag]}
                    for tag in sorted(old_tags.keys() | new_tags.keys())
                ], hide_index=True)
    else:
        st.info("No follower snapshots are saved.")
    if st.checkbox("Confirm deletion of all saved local snapshots") and st.button("Delete snapshot history"):
        try:
            delete_runs()
        except ProviderError as error:
            st.error(str(error))
            return
        st.rerun()


_PAGES = (
    "Market Pulse", "Competitors", "Campaigns", "Content Explorer", "Product Intelligence",
    "Opportunities", "Content Studio", "Ask SIGNAL", "Market History", "Reports",
)


def _store():
    return workspace_store()


def _collect_preferences(prefs, *, active_run=None):
    if not prefs.primary and active_run is None:
        raise ValueError("Add your primary Instagram profile URL.")
    today = datetime.now(timezone.utc).date()
    if active_run is not None:
        selection = active_run.selection
    elif prefs.period == "Custom range":
        if len(prefs.custom) != 2:
            raise ValueError("Select both publication dates.")
        selection = Selection(prefs.limit, *(date.fromisoformat(day) for day in prefs.custom))
    elif prefs.period == "Latest posts":
        selection = Selection(prefs.limit)
    else:
        selection = Selection(prefs.limit, today - timedelta(days=int(prefs.period.split()[1]) - 1), today)
    urls = [profile_url(name) for name in active_run.profiles] if active_run else [prefs.primary, *prefs.competitors]
    key = (tuple(username_from_url(url) for url in urls), selection)
    cached = st.session_state.get("live_recent")
    if active_run is None and cached and cached[0] == key and monotonic() < cached[1]:
        run = cached[2]
    else:
        provider = configured_provider(batch=True)
        bar = st.progress(0, text="Connecting to Instagram")

        def progress(index, total, username, failure):
            bar.progress(index / total, text=f"{index} of {total} brands checked")

        run = collect_market(provider, urls, selection, progress)
        bar.empty()
        if pilot_enabled() or is_hosted():
            try:
                _store().event("collection_finished")
            except (OSError, sqlite3.Error, ProviderError):
                st.warning("The collection completed. Its audit event could not be recorded.")
        if not run.failures and all(p.pagination_status in {"no_more_pages", "date_boundary", "post_limit"}
                                    for p in run.snapshots):
            st.session_state["live_recent"] = (key, monotonic() + 300, run)
    if not run.snapshots:
        for brand, error in run.failures.items():
            st.error(f"@{brand} · {error}")
        return
    st.session_state["live_run"] = run
    st.session_state["market_archived"] = False
    if active_run is None:
        st.session_state["market_prefs"] = prefs
    try:
        if active_run is None:
            _store().save(prefs)
        if prefs.retain:
            save_run(run)
    except (OSError, sqlite3.Error, ProviderError):
        st.session_state["pilot_notice"] = "Results are available in this session. Preferences or history could not be saved."
    st.session_state["market_return_to_pulse"] = True
    st.rerun()


def _draft_default(field, default):
    return st.session_state.get("market_draft", {}).get(field, default)


def _remember_field(field):
    st.session_state.setdefault("market_draft", {})[field] = st.session_state[f"setup_{field}"]


def _apply_preset():
    st.session_state["setup_competitors"] = "\n".join(map(profile_url, PRESETS))
    _remember_field("competitors")


def _setup(prefs, *, allow_live=True, allow_storage=None):
    if allow_storage is None:
        allow_storage = allow_live
    with st.container(key="market_setup"):
        _setup_controls(prefs, allow_live=allow_live, allow_storage=allow_storage)


def _setup_controls(prefs, *, allow_live=True, allow_storage=None):
    if allow_storage is None:
        allow_storage = allow_live
    st.markdown("#### 1. Add your brand")
    primary = st.text_input(
        "Your brand’s Instagram profile URL", placeholder="https://www.instagram.com/infinixindia/",
        value=_draft_default("primary", prefs.primary), key="setup_primary",
        on_change=_remember_field, args=("primary",),
    )
    verified = st.session_state.get("profile_verified")
    if st.button("Verify Instagram account", disabled=not allow_live):
        st.session_state.pop("profile_verified", None)
        verified = None
        try:
            verified = configured_provider(batch=True).profile_identity(primary)
            st.session_state["profile_verified"] = verified
        except (ValueError, ProviderError, PermissionError) as error:
            st.error(str(error))
    if verified:
        try:
            if username_from_url(primary) == verified["username"]:
                st.success(f"Verified Instagram handle @{verified['username']}")
                st.text(verified["name"])
        except ValueError:
            pass

    st.markdown("#### 2. Add competitors")
    st.button("Use smartphone competitor preset", on_click=_apply_preset)
    competitors = st.text_area(
        "Competitor profile URLs, one per line", placeholder="https://www.instagram.com/samsungindia/",
        value=_draft_default("competitors", "\n".join(prefs.competitors)), key="setup_competitors",
        on_change=_remember_field, args=("competitors",),
    )
    st.caption("Edit or remove any profile in the list. Up to five competitors are supported.")

    st.markdown("#### 3. Choose the analysis period")
    current_period = _draft_default("period", prefs.period)
    periods = PERIODS if current_period in PERIODS[4:] else PERIODS[:4]
    period = st.radio("Analysis period", periods, index=periods.index(current_period), horizontal=True,
                      key="setup_period", on_change=_remember_field, args=("period",))
    today = datetime.now(timezone.utc).date()
    default_range = tuple(date.fromisoformat(day) for day in prefs.custom) or (today - timedelta(days=29), today)
    interval = st.date_input(
        "Publication date range (UTC)", value=_draft_default("dates", default_range), max_value=today,
        key="setup_dates", on_change=_remember_field, args=("dates",),
    ) if period == "Custom range" else ()
    with st.expander("Advanced options"):
        limit = st.select_slider(
            "Maximum posts per brand", options=[10, 25, 50, 100], value=_draft_default("limit", prefs.limit),
            key="setup_limit", on_change=_remember_field, args=("limit",),
        )
        retain = st.checkbox("Save authorized snapshots to Market History", value=_draft_default("retain", prefs.retain),
                             key="setup_retain", on_change=_remember_field, args=("retain",))
    left, right = st.columns([1, 2])
    analyze_now = left.button("Analyze my market", type="primary", disabled=not allow_live)
    save_only = right.button("Save workspace preferences", disabled=not allow_storage)
    if not allow_storage:
        st.info("Stakeholder sign-in and hosted PostgreSQL access are required to save workspace preferences.")
    elif not allow_live:
        st.info("Neon persistence is available for acceptance testing. Meta collection remains disabled pending approval and security verification.")
    if analyze_now or save_only:
        try:
            validated = Preferences.verified(primary, competitors.splitlines(), period, limit, retain,
                                             tuple(day.isoformat() for day in interval))
            if period == "Custom range":
                if len(interval) != 2:
                    raise ValueError("Select both publication dates.")
                Selection(limit, *interval)
            if analyze_now:
                _collect_preferences(validated)
            else:
                _store().save(validated)
                st.session_state["market_prefs"] = validated
                st.success("Workspace preferences saved.")
        except (ValueError, ProviderError, PermissionError) as error:
            st.error(str(error))
        except (OSError, sqlite3.Error, ProviderError):
            st.warning("Workspace preferences could not be saved.")


def _saved_collection():
    try:
        stored = [item for item in reversed(read_runs()) if item.get("snapshots")]
    except (OSError, sqlite3.Error, ProviderError):
        st.warning("Saved collections could not be read.")
        return
    if not stored:
        st.info("No collections were kept. Enable snapshot retention in Advanced options for future runs.")
        return
    choices = {item["id"]: item for item in stored}
    selected = st.selectbox("Saved collection", list(choices), format_func=lambda key: (
        f"@{choices[key]['profiles'][0]} · {choices[key]['collected_at'][:16].replace('T', ' ')} UTC"
    ))
    if st.button("Open saved collection"):
        st.session_state["live_run"] = restore_run(choices[selected])
        st.session_state["market_archived"] = True
        st.session_state["market_return_to_pulse"] = True
        st.rerun()


def _report_bytes(run, table, posts, strategy, *, summary_only=False, selected=None):
    if pilot_enabled() or is_hosted():
        try:
            _store().event("report_exported")
        except (OSError, sqlite3.Error, ProviderError):
            st.warning("Report audit event could not be saved.")
    if not summary_only:
        return _report(run, table, posts, strategy, selected=selected)
    summary = [
        f"Primary brand @{run.profiles[0]} · {_period(run)}",
        f"{len(run.snapshots)} brands · {len(posts)} unique sampled posts · Updated {_freshness(run)}",
    ]
    measured = posts.dropna(subset=["interactions"])
    if len(measured):
        summary.append(f"Public interactions {quantity(measured.interactions.sum())} across {len(measured)} measured posts.")
    for item in strategy.gaps[:3]:
        summary.append(f"{item.action}. {item.measurement}")
        summary.extend(item.finding.links[:1])
    if not strategy.gaps and len(measured):
        post = next(measured.nlargest(1, "interactions").itertuples())
        summary.append(f"Top sampled post by @{post.brand} · {quantity(post.interactions)} interactions.")
        if pd.notna(post.permalink):
            summary.append(post.permalink)
    coverage = ", ".join(f"@{p.username} {p.pagination_status.replace('_', ' ')}" for p in run.snapshots)
    return to_pdf(Report("Market Pulse · Executive summary", False, [
        Section("Market and evidence", "\n".join(summary)),
        Section("Coverage and interpretation", coverage + ". Public interactions are likes plus comments. "
                "Post age, missing metrics and paid distribution can affect comparisons."),
    ], market=True))


def _reports(run, table, posts, strategy):
    heading("Reports", "Export an executive briefing or the evidence behind your market analysis.")
    optional = st.multiselect("Include in detailed PDF", ["Product and campaign evidence", "Performance and recommendations"],
                              default=["Product and campaign evidence", "Performance and recommendations"])
    files = [
        ("One-page executive PDF", lambda: _report_bytes(run, table, posts, strategy, summary_only=True),
         "market-summary.pdf", "application/pdf"),
        ("Detailed intelligence PDF", lambda: _report_bytes(run, table, posts, strategy, selected=optional),
         "market-report.pdf", "application/pdf"),
        ("Competitor comparison CSV", lambda: csv_bytes(table), "benchmark.csv", "text/csv"),
        ("Post-level CSV", lambda: csv_bytes(posts), "posts.csv", "text/csv"),
        ("Executive briefing Markdown", lambda: executive_text(run, posts, strategy), "briefing.md", "text/markdown"),
        ("Normalized dataset JSON", lambda: json.dumps(run.export(), default=str, ensure_ascii=False, indent=2),
         "instagram.json", "application/json"),
    ]
    for label, payload, filename, mime in files:
        session_download(label, payload, filename, mime, key=f"live-{filename}")


def _competitors(run, posts, table, strategy, labels, colors):
    heading("Competitors", "Compare brands or open an individual profile for its observed strategy.")
    mode = st.radio("View", ["Compare brands", "Brand profile"], horizontal=True)
    if mode == "Brand profile":
        name = st.selectbox("Brand", list(labels), format_func=labels.get)
        snap = next(profile for profile in run.snapshots if profile.username == name)
        row = table.loc[table.Brand.eq(name)].iloc[0]
        st.link_button(f"Open @{name} on Instagram", snap.profile_url)
        cols = st.columns(3)
        cols[0].metric("Followers", quantity(snap.followers_count), border=True)
        cols[1].metric("Posts analyzed", len(snap.posts), border=True)
        cols[2].metric("Median interactions", quantity(row["Median interactions"]), border=True)
        strategy_profiles(strategy, table, names=[name])
        post_cards(posts.loc[posts.brand.eq(name)].nlargest(3, "interactions"), labels)
        return
    selected = st.multiselect("Brands to compare", list(labels), default=list(labels), format_func=labels.get)
    filtered = table[table.Brand.isin(selected)]
    if len(filtered) < 2:
        st.info("Select at least two collected brands to compare.")
        return
    metric = st.radio("Engagement measure", ["Absolute interactions", "Follower-normalized"], horizontal=True)
    normalized = metric == "Follower-normalized"
    columns = ("Median follower rate (%)", "Mean follower rate (%)") if normalized else ("Median interactions", "Mean interactions")
    _comparison_chart(filtered, columns, colors, labels, percent=normalized)
    st.caption("Median shows typical measured performance. Public interactions and follower-normalized rates are separate measures.")
    rows = []
    patterns = {row["brand"]: row for row in engagement_patterns(posts)}
    for brand in selected:
        row = filtered.loc[filtered.Brand.eq(brand)].iloc[0]
        pattern = patterns.get(brand)
        share = pattern["top_share"] if pattern else None
        info = strategy.brands.get(brand, {})
        rows.append({"Brand": labels[brand], "Posts per week": quantity(row["Posts per week in observed span"], precision=1),
                     "Reels": quantity(row["Reel (%)"], "%"), "Images": quantity(row["Image (%)"], "%"),
                     "Carousels": quantity(row["Carousel (%)"], "%"), "Top post share": quantity(share * 100 if share is not None else None, "%"),
                     "Campaign candidates": sum(brand in candidate.brands for candidate in strategy.campaigns),
                     "Primary product signal": info["products"][0].label if info.get("products") else "—"})
    st.dataframe(rows, hide_index=True)
    with st.expander("Content pillars and supporting posts"):
        strategy_profiles(strategy, table, names=selected)


def _settings(prefs, *, allow_live=True, allow_storage=None):
    if allow_storage is None:
        allow_storage = allow_live
    heading("Settings and help", "Manage your watchlist and share feedback about the pilot.")
    with st.expander("Workspace configuration", expanded=True):
        _setup(prefs, allow_live=allow_live, allow_storage=allow_storage)
    if is_hosted() and allow_storage:
        with st.expander("Meta credential configuration", expanded=False):
            config, access = hosted_access()
            status = meta_configuration_status(config, access)
            for label, configured in status.items():
                st.write(f"{label}: {'configured' if configured else 'missing or malformed'}")
            st.caption(
                "Presence and format only; token type, scopes and Meta approval are not checked. "
                "Secret values are never displayed, and this check sends no Meta request."
            )
    if is_hosted() and allow_live:
        with st.expander("Meta connection status"):
            try:
                store = _store()
                if st.button("Check Business Discovery access"):
                    config, _ = hosted_access()
                    configured_provider().profile_identity(config["health_profile_url"])
                    st.success("Meta accepted the configured Business Discovery request.")
                health = store.health()
                if health:
                    st.text(f"Meta status: {health[0]} · last checked {health[1]:%Y-%m-%d %H:%M %Z}")
                else:
                    st.caption("No hosted Meta request has been recorded for this credential.")
            except (ProviderError, PermissionError, ValueError) as error:
                st.warning(str(error))
    elif is_hosted() and allow_storage:
        st.info(
            "Meta actions are available only to allowlisted developer testers in developer test mode, "
            "or after production approval and security verification."
        )
    if not allow_storage:
        st.info("Stakeholder sign-in and hosted PostgreSQL access are required for private settings and persistence.")
        return
    with st.form("feedback-form"):
        st.subheader("Stakeholder feedback")
        topic = st.selectbox("What would you like to rate?", FEEDBACK_TOPICS)
        rating = st.radio("Rating", ["Helpful", "Needs work"], horizontal=True)
        if st.form_submit_button("Save feedback"):
            try:
                _store().feedback(topic, rating)
                st.success("Feedback saved privately.")
            except (OSError, sqlite3.Error, ProviderError):
                st.warning("Feedback could not be saved.")
    st.caption("Use Market History to manage retained snapshots. Feedback stores only category and rating.")


def _show_market_page(page):
    st.session_state["market_settings"] = False
    st.session_state["market_nav"] = page


def _open_settings():
    st.session_state["market_settings"] = True
    st.session_state["market_nav"] = None


def market_page(ai_factory=None, *, allow_live=True, allow_storage=None):
    if allow_storage is None:
        allow_storage = allow_live
    styles()
    if st.session_state.pop("market_return_to_pulse", False):
        _show_market_page("Market Pulse")
    if "market_prefs" not in st.session_state:
        if not allow_storage:
            st.session_state["market_prefs"] = Preferences()
        else:
            try:
                st.session_state["market_prefs"] = _store().load()
            except (OSError, sqlite3.Error, ValueError, ProviderError):
                st.session_state["market_prefs"] = Preferences()
                st.warning("Saved configuration could not be loaded.")
    if not allow_live:
        st.session_state.pop("live_run", None)
        st.session_state.pop("live_recent", None)
        st.session_state.pop("market_archived", None)
    prefs = st.session_state["market_prefs"]
    run = st.session_state.get("live_run")
    with st.sidebar:
        page = st.radio("Market navigation", _PAGES,
                        index=None if st.session_state.get("market_settings") else 0, key="market_nav",
                        on_change=lambda: st.session_state.update(market_settings=False)) or "Market Pulse"
        st.divider()
        st.button("Settings and help", width="stretch", on_click=_open_settings)
        if st.session_state.get("market_settings"):
            page = "Settings and help"
        if run:
            st.caption(f"Instagram data · {len(run.snapshots)} brands")
            st.caption(_freshness(run))
        else:
            st.caption("Configure your market to start.")
    with st.container(key="market_shell"):
        if notice := st.session_state.pop("pilot_notice", None):
            st.warning(notice)
        if page == "Settings and help":
            _settings(prefs, allow_live=allow_live, allow_storage=allow_storage)
            return
        if not run or not run.snapshots:
            if page == "Market History":
                heading("Market History", "Open an authorized snapshot from an earlier collection.")
                if allow_storage:
                    _saved_collection()
                else:
                    st.info("Stakeholder sign-in and hosted PostgreSQL access are required to access saved history.")
                st.button("Go to market setup", on_click=_show_market_page, args=("Market Pulse",))
                return
            if page != "Market Pulse":
                heading(page, f"Collect Instagram posts before viewing {page}. Your workspace preferences can be reused.")
                st.button("Go to market setup", type="primary", on_click=_show_market_page, args=("Market Pulse",))
                return
            heading("Set up your market", "Add Instagram brands, choose a date range and get your first market briefing.")
            _setup(prefs, allow_live=allow_live, allow_storage=allow_storage)
            return

        frames, posts, strategy, seconds = analysis_for_run(run)
        table = benchmark(run, frames)
        labels = {profile.username: _label(profile) for profile in run.snapshots}
        colors = dict(zip(run.profiles, _PALETTE))
        identity, actions = st.columns([3, 1.2], vertical_alignment="center")
        with identity:
            header(labels.get(run.profiles[0], f"@{run.profiles[0]}"), _period(run), _freshness(run))
        with actions:
            if st.button("Refresh data", width="stretch"):
                try:
                    _collect_preferences(prefs, active_run=run)
                except (ValueError, ProviderError, PermissionError) as error:
                    st.error(str(error))
            session_download("Export summary", lambda: _report_bytes(run, table, posts, strategy, summary_only=True),
                             "market-summary.pdf", "application/pdf", key="global-summary")
        if st.session_state.get("market_archived"):
            st.info("Saved collection. The timestamps below refer to the original collection.")
        for brand, error in run.failures.items():
            st.warning(f"@{brand} · {error}")
        if page == "Market Pulse":
            _overview(run, posts, labels, table, strategy, seconds)
        elif page == "Competitors":
            _competitors(run, posts, table, strategy, labels, colors)
        elif page == "Campaigns":
            campaigns_view(posts, strategy, labels, colors)
        elif page == "Content Explorer":
            content_explorer(posts, strategy, labels)
        elif page == "Product Intelligence":
            products_view(strategy, labels)
        elif page == "Opportunities":
            opportunity_cards(strategy, board=True)
        elif page == "Content Studio":
            ideas_studio(strategy)
        elif page == "Ask SIGNAL":
            strategic_analyst(run, posts, table, strategy, ai_factory)
        elif page == "Market History":
            heading("Market History", "Compare observations from authorized saved collections.")
            show_changes(run, strategy)
            with st.expander("Open an earlier saved collection"):
                _saved_collection()
            _history()
        elif page == "Reports":
            _reports(run, table, posts, strategy)
