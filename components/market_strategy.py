"""Executive presentation and evidence drill-down for private Instagram runs."""

from dataclasses import replace
from datetime import datetime, timedelta
from time import monotonic

import pandas as pd
import streamlit as st

from live_data import ProviderError, Selection
from live_data.analyst import route
from live_data.history import read_runs, restore_run, snapshot_changes
from live_data.market import _age_readout, briefing, engagement_patterns, evidence_links, post_frame
from live_data.strategy import analyze, idea


def analysis_for_run(run):
    cached = st.session_state.get("market_analysis")
    if cached and cached[0] == run.id:
        return cached[1:]
    began = monotonic()
    frames = [post_frame(profile) for profile in run.snapshots]
    posts = pd.concat(frames, ignore_index=True)
    strategy = analyze(run, posts)
    result = frames, posts, strategy, monotonic() - began
    st.session_state["market_analysis"] = (run.id, *result)
    return result


def _links(finding, limit=5):
    if finding.links:
        st.markdown(" · ".join(f"[Post {i}]({link})" for i, link in enumerate(finding.links[:limit], 1)))


def finding_card(finding, *, opened=False):
    values = finding.metrics
    with st.expander(f"{finding.label} · {', '.join(finding.brands)} · {finding.sample_size} posts", expanded=opened):
        st.caption(f"{finding.kind} · {finding.confidence}")
        start, end = values["first"], values["last"]
        rate = values["mean_follower_rate"]
        count = values["interactions"]
        median = values["median"]
        st.text(f"Observed {start or '—'} to {end or '—'} · {values['measured_posts']} measured posts")
        st.text("Public interactions " + (f"{count:,}" if count is not None else "—") +
                " · Median " + (f"{median:,.0f}" if median is not None else "—") +
                " · Mean follower rate " + (f"{rate:.2f}%" if rate is not None else "—"))
        st.text("Format mix  " + (" · ".join(f"{fmt} {n}" for fmt, n in values["format_mix"].items()) or "Unknown"))
        for field, label in (("messaging", "Observed messaging"), ("campaigns", "Associated candidates")):
            if values.get(field):
                st.text(f"{label} · " + " · ".join(values[field]))
        _links(finding)
        st.caption(f"Evidence {finding.id} · {finding.method} {finding.limitation}")
        st.caption(finding.coverage)


def _filter_findings(findings, brands, search):
    return [item for item in findings if (not brands or set(brands) & set(item.brands))
            and (not search or search.casefold() in item.label.casefold())]


def catalog(title, findings, *, scope=(), key):
    st.subheader(title)
    names = sorted({brand for finding in findings for brand in finding.brands})
    brands = list(scope) or st.multiselect("Filter by brand", names, key=f"{key}-brands")
    search = st.text_input("Search by name or topic", key=f"{key}-query", max_chars=120)
    selected = _filter_findings(findings, brands, search)
    if not selected:
        st.info("No supporting posts match these filters.")
        return
    for item in selected[:18]:
        finding_card(item)
    if len(selected) > 18:
        st.caption(f"Showing 18 of {len(selected)}. Narrow the filters to see other findings.")


def strategy_profiles(strategy, table, *, names=(), key="strategy"):
    st.subheader("Competitor strategies")
    st.caption("Observed content pillars and formats from public posts. Captions can suggest an approach without revealing intent.")
    if not strategy.brands:
        st.info("No posts were found for this sample.")
        return
    selected = list(names) or st.multiselect("Brands to compare", list(strategy.brands), key=f"{key}-brands")
    for brand in selected or strategy.brands:
        item = strategy.brands.get(brand)
        if item is None:
            continue
        stats, engagement = item["stats"], item["engagement"]
        with st.expander(f"@{brand} · {item['posts']} posts", expanded=True):
            if engagement is not None:
                concentration = engagement["top_share"]
                st.text(f"Typical post  {engagement['median']:,.0f} interactions · "
                        f"Mean  {engagement['mean']:,.0f}" +
                        (f" · Leading post share  {concentration:.0%}" if concentration is not None else ""))
            frequency = table.loc[table.Brand.eq(brand), "Posts per week in observed span"]
            if len(frequency) and pd.notna(frequency.iloc[0]):
                st.text(f"Observed publishing rate  {frequency.iloc[0]:.1f} sampled posts per week")
            st.text("Formats  " + (" · ".join(f"{fmt} {n}" for fmt, n in stats["format_mix"].items()) or "Unavailable"))
            for field, title in (("themes", "Content pillars"), ("products", "Product mentions")):
                st.markdown(f"**{title}**")
                if not item[field]:
                    st.caption("No rule-supported matches.")
                for f in item[field][:4]:
                    st.text(f"{f.label} · {f.sample_size} posts")
                    _links(f, 2)
            campaign_groups = [item for item in strategy.campaigns if brand in item.brands]
            if campaign_groups:
                st.markdown("**Campaign signals**")
                for group in campaign_groups[:2]:
                    st.text(f"{group.label} · {group.sample_size} posts")
                    _links(group, 2)
            if len(item["top"]):
                st.markdown("**Highest measured posts**")
                st.markdown(" · ".join(evidence_links(item["top"])))


def _open_idea(item):
    st.session_state["studio_opportunity"] = item.finding.id
    st.session_state["market_nav"] = "Content Studio"


def _objective(label):
    if any(word in label.lower() for word in ("community", "gaming", "giveaway", "creator")):
        return "Community participation"
    if any(word in label.lower() for word in ("launch", "seasonal", "entertainment", "format")):
        return "Awareness"
    return "Feature consideration"


def opportunity_cards(strategy, names=(), *, board=False):
    st.title("Opportunities") if board else st.subheader("Content opportunities")
    st.caption("Evidence-backed experiments to consider. Public activity does not predict business results.")
    candidates = [item for item in strategy.gaps if not names or set(names) & set(item.finding.brands)]
    if board and candidates:
        left, center, right = st.columns(3)
        theme = left.selectbox("Theme", ["Any"] + [item.finding.label for item in candidates])
        objective = center.selectbox("Suggested objective", ["Any", "Awareness", "Feature consideration",
                                                            "Community participation"])
        product = right.selectbox("Related product", ["Any"] + sorted({item.label for item in strategy.products}))
        product_posts = {post for item in strategy.products if item.label == product for post in item.posts}
        candidates = [item for item in candidates if (theme == "Any" or item.finding.label == theme)
                      and (objective == "Any" or _objective(item.finding.label) == objective)
                      and (product == "Any" or product_posts.intersection(item.finding.posts))]
    if not candidates:
        st.info("No gap met these filters. Try a shared window with at least eight captioned posts per brand.")
        return
    for item in candidates:
        f = item.finding
        with st.container(border=True):
            st.markdown(f"**{item.action}**")
            st.caption(f"{f.label} · {_objective(f.label)} · {f.confidence}")
            for peer, compare in f.metrics["comparisons"].items():
                st.text(f"@{peer} {compare['peer']} posts · your brand {compare['primary']} · {compare['days']}")
            st.write(item.reason)
            st.write(item.experiment)
            st.caption(f"{item.format} · {item.measurement}")
            _links(f, 4)
            st.caption(f"Evidence {f.id} · {f.limitation} {f.coverage}")
            if board:
                st.button("Use in Content Studio", key=f"studio-{f.id}", on_click=_open_idea, args=(item,))


def ideas_studio(strategy, *, key="ideas"):
    st.title("Content Studio") if key == "ideas" else st.subheader("Content Studio")
    st.caption("Create original concepts and copy a draft for the team. Select evidence when it fits your brief.")
    opportunities = {item.finding.id: item for item in strategy.gaps}
    chosen = st.session_state.get("studio_opportunity") if key == "ideas" else None
    options = [None, *opportunities]
    selected = st.selectbox("Relevant market opportunity", options, index=options.index(chosen) if chosen in options else 0,
                            format_func=lambda value: opportunities[value].finding.label if value else "No opportunity selected",
                            key=f"{key}-opportunity-{chosen}")
    opportunity = opportunities.get(selected)
    candidates = {item.label: item for item in (*strategy.features, *strategy.themes)}
    if opportunity:
        candidates = {opportunity.finding.label: opportunity.finding, **{
            label: finding for label, finding in candidates.items() if label != opportunity.finding.label
        }}
    with st.form(f"{key}-form"):
        columns = st.columns(2)
        product = columns[0].text_input("Product or working name", max_chars=100)
        theme = columns[1].selectbox("Content theme", list(candidates) or ["Product demonstration"])
        objective = columns[0].selectbox("Campaign objective", ["Show a feature", "Build launch awareness", "Invite community participation"])
        formats = ["Reel", "Carousel", "Campaign"]
        preferred = str(opportunity.format).title() if opportunity else None
        fmt = columns[1].selectbox("Format", formats, index=formats.index(preferred) if preferred in formats else 0)
        audience = columns[0].text_input("Intended audience", max_chars=150)
        tone = columns[1].selectbox("Brand tone", ["Direct", "Playful", "Expert"])
        if st.form_submit_button("Create an original concept", type="primary"):
            st.session_state[f"{key}-idea"] = idea(product, objective, fmt, audience, tone, theme, candidates.get(theme))
    result = st.session_state.get(f"{key}-idea")
    if result:
        with st.container(border=True):
            st.text(result["concept"])
            st.caption("Creative draft · " + result["direction"])
            st.markdown("**Hook, caption and call to action**")
            st.code("\n\n".join([result["hook"], result["caption"], result["cta"]]), language=None, wrap_lines=True)
            st.markdown("**Storyboard**")
            for index, frame in enumerate(result["storyboard"], 1):
                st.write(f"{index}. {frame}")
            st.markdown("**A/B test**")
            st.write(result["ab"])
            st.caption(result["measurement"])
            if evidence := result["inspiration"]:
                st.caption(f"Evidence inspiration · {evidence.label} · {evidence.sample_size} observed posts")
                _links(evidence, 3)


def executive_text(run, posts, strategy):
    raw = briefing(run, posts)
    summary, _, rest = raw.partition("### What drove performance")
    highlights, _, rest = rest.partition("### Campaigns and content strategy")
    movements, _, rest = rest.partition("### What to test next")
    _, _, limits = rest.partition("### How to read this sample")
    parts = [
        summary.replace("# Market briefing", "").replace("### Market at a glance", "### Market in 60 seconds").strip(),
        "### Competitor movements",
    ]
    for brand, profile in strategy.brands.items():
        signals = profile["products"][:1] or profile["themes"][:1]
        for item in signals:
            link = f" [Evidence]({item.links[0]})" if item.links else ""
            parts.append(f"@{brand} published {item.sample_size} sampled posts mentioning **{item.label}**." + link)
    for emerging in strategy.emerging[:2]:
        parts.append(f"**{emerging.label}** rose in the sampled captions for {', '.join(emerging.brands)} "
                     "over two equal slices. Treat this as a signal to investigate.")
    parts.extend(["### Performance highlights", highlights.strip(), "### What is working", movements.strip(),
                  "### What deserves attention"])
    if strategy.gaps:
        for item in strategy.gaps[:3]:
            f = item.finding
            parts.append(f"**{f.label}** showed a frequency gap on overlapping observed dates. Evidence {f.id}.")
    else:
        parts.append("The current sample did not meet the thresholds for a cross-brand content gap.")
    parts.append("### Recommended next actions")
    for item in strategy.gaps[:5]:
        link = " ".join(f"[Source {i}]({url})" for i, url in enumerate(item.finding.links[:3], 1))
        parts.append(f"**{item.action}.** {item.experiment} {item.measurement} {link}")
    if not strategy.gaps:
        parts.append("Collect a shared window with more captioned posts before prioritizing cross-brand tests.")
    parts.extend(["### Evidence and limitations", limits.strip()])
    return "\n\n".join(parts)


def show_changes(run, strategy):
    st.subheader("What changed?")
    try:
        records = read_runs()
    except ProviderError as error:
        st.warning(str(error))
        return
    earlier = [record for record in records if record["collected_at"] < run.collected_at
               and record["profiles"][0] == run.profiles[0] and record["snapshots"]]
    if not earlier:
        st.info("Save a prior run to local history and collect a fresh snapshot to compare them.")
        return
    previous = restore_run(earlier[-1])
    before = analyze(previous, pd.concat([post_frame(snapshot) for snapshot in previous.snapshots], ignore_index=True))
    changes = snapshot_changes(previous, run, before, strategy)
    st.caption("Manual snapshots. Newly observed items may have been published earlier or omitted from the previous sample.")
    st.caption(f"Sample selection · {previous.selection.start or 'Latest posts'} to "
               f"{previous.selection.end or 'collection'} versus {run.selection.start or 'latest posts'} to "
               f"{run.selection.end or 'collection'}. Differences in windows affect sample counts.")
    for item in changes:
        with st.expander(f"@{item['brand']}", expanded=True):
            st.text(f"Sampled posts {item['observed_posts'][0]} → {item['observed_posts'][1]}")
            if item["followers"] is not None:
                st.text(f"Observed follower change {item['followers']:+,}")
            for label, field in (("Published since prior snapshot", "newly_published"),
                                 ("Newly observed older or undated posts", "newly_seen_older")):
                st.text(f"{label} · {len(item[field])}")
                for post in item[field][:3]:
                    if post.permalink:
                        st.link_button("Open Instagram post", post.permalink)
            for post, delta in item["shared_metric_changes"][:3]:
                if post.permalink:
                    st.markdown(f"[Shared post]({post.permalink}) · {delta:+,} interactions")
            for field in ("products", "campaigns"):
                for finding in item[field][:4]:
                    st.text(f"Newly observed {field.removesuffix('s')} · {finding.label}")
                    _links(finding, 2)
            st.dataframe(pd.DataFrame(item["themes"], columns=["Theme", "Earlier sample", "Current sample"]),
                         hide_index=True)


def strategic_analyst(run, posts, table, strategy, ai_factory=None):
    st.title("Ask SIGNAL")
    st.caption("Ask about the selected market and inspect the posts behind the answer.")
    suggestions = [
        "What are my competitors doing differently?", "Which campaigns should we investigate?",
        "What products is Samsung promoting?", "Where does Infinix have content gaps?",
        "What should my marketing team test next week?", "What changed since our previous analysis?",
    ]
    suggested = st.selectbox("Suggested questions", suggestions)
    use_ai = st.checkbox("Allow Gemini to route my question", disabled=ai_factory is None)
    clicked = st.button("Ask suggested question")
    entered = st.chat_input("Ask a strategic question", max_chars=300)
    thread = st.session_state.get("strategy_thread", [])
    thread = [item for item in thread if item[0] == run.id]
    if entered or clicked:
        question = entered or suggested
        start = monotonic()
        response = route(question, ai_factory() if use_ai else None)
        thread = (*thread[-7:], (run.id, question, response, monotonic() - start, use_ai))
        st.session_state["strategy_thread"] = thread
    if not thread:
        st.info("Try a suggested question or ask about products, strategy, campaigns or historical change.")
        return
    result = thread[-1]
    if len(thread) > 1:
        with st.expander("Earlier questions"):
            prior = st.selectbox("Reopen a previous answer", options=list(range(len(thread) - 1)), index=None,
                                 format_func=lambda index: thread[index][1])
            if prior is not None:
                result = thread[prior]
    _, question, intent, seconds, optional = result
    with st.chat_message("user"):
        st.text(question)
    with st.chat_message("assistant"):
        _render_answer(run, posts, table, strategy, question, intent, seconds, optional)
    st.caption("Follow up by asking about a single brand, its campaigns, or what changed since the previous analysis.")


def _render_answer(run, posts, table, strategy, question, intent, seconds, optional):
    query = question.lower()
    if "this month" in query or "this week" in query:
        as_of = datetime.fromisoformat(run.collected_at).date()
        start = as_of.replace(day=1) if "this month" in query else as_of - timedelta(days=as_of.weekday())
        dated = posts.date.dt.tz_convert("UTC").dt.date
        posts = posts[dated.between(start, as_of)]
        run = replace(run, selection=Selection(run.selection.limit, start, as_of))
        strategy = analyze(run, posts)
        table = table.loc[table.Brand.isin(strategy.brands)].copy()
        for brand, sample in posts.groupby("brand"):
            dated = sample.date.dropna().dt.normalize()
            span = (dated.max() - dated.min()).days + 1 if len(dated) else None
            table.loc[table.Brand.eq(brand), "Posts"] = len(sample)
            table.loc[table.Brand.eq(brand), "Posts per week in observed span"] = len(dated) * 7 / span if span else None
        st.caption(f"Showing collected posts dated {start:%d %b}–{as_of:%d %b} UTC. "
                   "Date filtering does not fill gaps in the original collection.")
    words = set(question.lower().replace(",", " ").replace("?", " ").split())
    names = [name for name in run.profiles if name in words or name.replace("_", "").removesuffix("india") in words
             or name == "iqooind" and "iqoo" in words]
    scoped = posts[posts.brand.isin(names)] if names else posts
    if intent == "strategies":
        strategy_profiles(strategy, table, names=names, key="ask")
    elif intent in {"products", "campaigns", "themes"}:
        groups = (*strategy.products, *strategy.features) if intent == "products" else getattr(strategy, intent)
        if intent == "campaigns":
            groups = sorted(groups, key=lambda item: -(item.metrics["median"] or 0))
        groups = _filter_findings(groups, names, "")
        if intent == "campaigns" and "gaming" in words:
            gaming_ids = {post for finding in strategy.themes if finding.label == "Gaming and esports"
                          for post in finding.posts}
            groups = [finding for finding in groups if gaming_ids.intersection(finding.posts)]
        if intent == "campaigns" and any(word in words for word in ("unusual", "unusually", "outliers")):
            outliers = {str(post) for row in engagement_patterns(scoped) for post in row["outliers"].post_id}
            groups = [finding for finding in groups if outliers.intersection(finding.posts)]
            st.caption("Shows candidates containing a post that crossed the within-brand upper outlier fence.")
        if not groups:
            st.info("No supported match in the current sample.")
        for finding in groups[:5]:
            finding_card(finding)
    elif intent == "opportunities":
        opportunity_cards(strategy, names)
    elif intent == "briefing":
        st.markdown(executive_text(run, posts, strategy))
    elif intent == "ideas":
        ideas_studio(strategy, key="ask-ideas")
    elif intent == "history":
        show_changes(run, strategy)
    elif intent == "typical":
        st.write(_age_readout(scoped.dropna(subset=["interactions"])))
        st.caption("See the benchmark for sample medians and measured coverage.")
    elif intent in {"posts", "comments", "frequency", "formats"}:
        if intent == "frequency":
            st.dataframe(table[["Brand", "Posts", "Posts per week in observed span"]], hide_index=True)
        elif intent == "formats":
            st.dataframe(scoped.groupby("format")["interactions"].agg(["count", "mean", "median"]))
        else:
            metric = "comments" if intent == "comments" else "interactions"
            st.dataframe(scoped.dropna(subset=[metric]).nlargest(5, metric)[["brand", metric, "permalink"]],
                         hide_index=True, column_config={"permalink": st.column_config.LinkColumn("Evidence")})
    else:
        st.info("That answer is unavailable from public posts. Try a suggested question about strategy, products, or campaigns.")
    if optional:
        st.caption(f"Question routing took {seconds:.2f}s, including Gemini when the local rules did not match.")
