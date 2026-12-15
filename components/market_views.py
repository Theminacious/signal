"""Gallery, campaign and product views built from the collected evidence."""

import pandas as pd
import plotly.express as px
import streamlit as st

from components.market_design import format_placeholder
from components.market_strategy import finding_card
from live_data.market import evidence_links


def quantity(value, suffix="", precision=0):
    return "—" if pd.isna(value) else f"{value:,.{precision}f}{suffix}"


def post_cards(posts, labels, *, themes=None):
    if posts.empty:
        st.info("No posts match these filters. Try another date range or fewer filters.")
        return
    themes = themes or {}
    rows = list(posts.itertuples())
    for start in range(0, len(rows), 3):
        for column, row in zip(st.columns(3), rows[start:start + 3]):
            with column, st.container(border=True):
                fmt = str(row.format).title() if pd.notna(row.format) else ""
                format_placeholder(fmt)
                st.text(labels.get(row.brand, row.brand))
                day = row.date.strftime("%d %b %Y") if pd.notna(row.date) else "Date unavailable"
                tag = themes.get(str(row.post_id))
                st.caption(f"{day} · {tag}" if tag else day)
                caption = " ".join(row.caption.split()) if isinstance(row.caption, str) and row.caption else "Caption unavailable"
                st.text(caption[:168] + ("…" if len(caption) > 168 else ""))
                st.markdown(f"**{quantity(row.interactions)}** public interactions")
                st.caption(f"{quantity(row.likes)} likes · {quantity(row.comments)} comments · "
                           f"{quantity(row.follower_rate, '%', 2)} of followers")
                if pd.notna(row.permalink):
                    st.link_button("Open original post", row.permalink, key=f"card-{row.brand}-{row.post_id}")


def _matching_indices(posts, candidates, selected):
    if not selected:
        return posts
    ids = {ident for item in candidates if item.id in selected for ident in item.posts}
    return posts[posts.post_id.astype(str).isin(ids)]


def content_explorer(posts, strategy, labels):
    st.title("Content Explorer")
    st.caption("Find the posts behind competitor performance and open the originals on Instagram.")
    with st.expander("Filters", expanded=True):
        left, right = st.columns(2)
        brands = left.multiselect("Brand", sorted(posts.brand.dropna().unique()), format_func=labels.get)
        formats = right.multiselect("Format", sorted(posts["format"].dropna().unique()))
        search = left.text_input("Caption contains", max_chars=150)
        minimum = right.number_input("Minimum public interactions", min_value=0, value=0)
        selected = []
        for column, name, group in (
            (left, "Product", strategy.products), (right, "Campaign", strategy.campaigns),
            (left, "Theme", strategy.themes),
        ):
            lookup = {item.id: f"{item.label} · @{item.brands[0]}" for item in group}
            values = column.multiselect(name, list(lookup), format_func=lookup.get)
            selected.append((group, values))
        dated = posts.date.dropna()
        date_filter = right.date_input("Publication dates", (), min_value=dated.min().date(),
                                       max_value=dated.max().date()) if len(dated) else ()
    filtered = posts
    if brands:
        filtered = filtered[filtered.brand.isin(brands)]
    if formats:
        filtered = filtered[filtered["format"].isin(formats)]
    if search:
        filtered = filtered[filtered.caption.str.contains(search, regex=False, case=False, na=False)]
    if minimum:
        filtered = filtered[filtered.interactions.ge(minimum)]
    if len(date_filter) == 2:
        filtered = filtered[filtered.date.dt.date.between(*date_filter)]
    for group, values in selected:
        filtered = _matching_indices(filtered, group, values)
    left, right = st.columns(2)
    view = left.radio("View", ["Gallery", "Analytics table"], horizontal=True)
    sort = right.selectbox("Sort by", ["Public interactions", "Newest", "Follower-normalized engagement"])
    field = {"Public interactions": "interactions", "Newest": "date", "Follower-normalized engagement": "follower_rate"}[sort]
    ranked = filtered.sort_values(field, ascending=False, na_position="last")
    st.caption(f"{len(ranked):,} posts")
    if view == "Analytics table":
        st.dataframe(ranked[["brand", "date", "format", "likes", "comments", "interactions", "follower_rate", "permalink"]],
                     hide_index=True, column_config={
                         "permalink": st.column_config.LinkColumn("Evidence", display_text="Open post"),
                         "date": st.column_config.DatetimeColumn("Published", format="DD MMM YYYY"),
                         "follower_rate": st.column_config.NumberColumn("Follower rate (%)", format="%.2f"),
                     })
    else:
        page = st.number_input("Gallery page", 1, max(1, (len(ranked) + 8) // 9), 1)
        themes = {pid: group.label for group in (*strategy.themes, *strategy.campaigns) for pid in group.posts}
        post_cards(ranked.iloc[(page - 1) * 9:page * 9], labels, themes=themes)


def campaigns_view(posts, strategy, labels, colors):
    st.title("Campaigns")
    st.caption("Discover repeated campaign signals, then inspect the dates and supporting posts.")
    if not strategy.campaigns:
        st.info("No campaign candidates met the evidence rules in this sample.")
        return
    brands = st.multiselect("Filter by brand", sorted({item.brands[0] for item in strategy.campaigns}),
                            format_func=labels.get)
    items = [item for item in strategy.campaigns if not brands or bool(set(brands) & set(item.brands))]
    lookup = {item.id: item for item in items}
    selected = st.selectbox("Campaign to inspect", list(lookup), index=None,
                            format_func=lambda key: f"{lookup[key].label} · {labels.get(lookup[key].brands[0])}")
    if selected:
        item = lookup[selected]
        finding_card(item, opened=True)
        sample = posts[posts.post_id.astype(str).isin(item.posts)].dropna(subset=["date"]).copy()
        sample["Day"] = sample.date.dt.floor("D")
        if len(sample):
            series = sample.groupby("Day").size().rename("Observed posts").reset_index()
            chart = px.bar(series, x="Day", y="Observed posts", color_discrete_sequence=[colors[item.brands[0]]])
            chart.update_layout(height=230, margin=dict(l=8, r=8, t=10, b=10))
            chart.update_xaxes(tickformat="%d %b")
            st.plotly_chart(chart, width="stretch", config={"displayModeBar": False})
        post_cards(sample.sort_values("interactions", ascending=False).head(3), labels)
        return
    for item in items[:9]:
        with st.container(border=True):
            st.markdown(f"**{item.label}** · @{item.brands[0]}")
            st.caption(f"{item.kind} · {item.confidence}")
            metrics = item.metrics
            st.text(f"{metrics['first'] or '—'} to {metrics['last'] or '—'} · {item.sample_size} posts")
            st.caption(f"{quantity(metrics['interactions'])} interactions · median {quantity(metrics['median'])}")
            if metrics.get("messaging"):
                st.text("Messaging · " + " · ".join(metrics["messaging"]))
            if item.links:
                st.link_button("View supporting post", item.links[0], key=f"campaign-{item.id}")


def products_view(strategy, labels):
    from components.market_strategy import catalog

    st.title("Product Intelligence")
    st.caption("Models, series and features mentioned in captions. Product specifications are unverified.")
    view = st.radio("View", ["Models and series", "Feature comparison"], horizontal=True)
    if view == "Models and series":
        catalog("Observed products", strategy.products, key="product-board")
        return
    rows = [{"Feature": item.label, "Brand": labels.get(item.brands[0], item.brands[0]),
             "Mentions": item.sample_size} for item in strategy.features if " · " not in item.label]
    if rows:
        matrix = pd.DataFrame(rows).pivot_table(index="Feature", columns="Brand", values="Mentions", aggfunc="sum")
        width = st.multiselect("Compare brands", list(matrix.columns), default=list(matrix.columns)[:3])
        if width:
            st.dataframe(matrix[width], height=330)
        st.caption("Blank means no matched caption in this sample. Different posting volumes affect totals.")
    catalog("Feature evidence", strategy.features, key="feature-board")
