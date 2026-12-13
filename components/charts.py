"""Accessible, consistently styled Plotly views for the evidence workspace."""

import plotly.express as px
import streamlit as st

ACCENT = "#2B6855"


def _theme(fig, height=300):
    fig.update_layout(
        template="plotly_white", height=height, paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        font=dict(size=12, family="Arial, sans-serif", color="#31493E"),
        margin=dict(l=8, r=20, t=17, b=28), legend_title_text="",
    )
    fig.update_xaxes(automargin=True, gridcolor="#E6ECE4", zeroline=False)
    fig.update_yaxes(automargin=True, gridcolor="#E6ECE4", zeroline=False)
    return fig


def evidence_chart(finding):
    evidence = finding.evidence
    if finding.rule == "composition":
        fig = px.bar(evidence.table, x="Period", y="Share", color="Component",
                     color_discrete_sequence=["#225847", "#4A806E", "#75A392", "#A4C3B4"],
                     barmode="stack", hover_data=["Count", "Complete posts"])
        fig.update_yaxes(tickformat=".0%")
    elif evidence.chart:
        column, metric = evidence.chart
        data = evidence.table
        if finding.rule == "deterioration":
            data = data[data["Segment"].eq("All measured posts")].drop(columns="Segment")
        if finding.rule == "compare" and "Group" in data:
            data = data[data["Group"].eq("All matching records")].drop(columns="Group")
        data = data.head(18)
        fig = px.bar(data, y=column, x=metric, orientation="h", color_discrete_sequence=[ACCENT],
                     hover_data=list(data.columns.difference([column, metric]))[:5])
        fig.update_yaxes(type="category", autorange="reversed", title=None)
        if metric.endswith("share"):
            fig.update_xaxes(tickformat=".0%")
    else:
        return
    st.plotly_chart(_theme(fig), width="stretch", config={"displayModeBar": False}, key=f"chart-{finding.id}")


def content_chart(frame, metric):
    data = frame.dropna(subset=[metric]).copy()
    if data.empty:
        return
    fig = px.scatter(data, x="Rows", y=metric, size="Rows", size_max=29,
                     hover_name="Category", custom_data=["Category"], color_discrete_sequence=[ACCENT])
    fig.update_traces(marker=dict(opacity=.78, line=dict(width=1, color="#225847")),
                      hovertemplate="<b>%{customdata[0]}</b><br>Published rows: %{x}<br>Median: %{y:,.1f}<extra></extra>")
    fig.update_xaxes(title="Published rows")
    st.plotly_chart(_theme(fig, height=320), width="stretch", config={"displayModeBar": False}, key="category-chart")


def mix_chart(frame):
    if frame.empty:
        return
    fig = px.bar(frame, x="Account", y="Share of rows", color="Value", hover_data=["Rows"],
                 color_discrete_sequence=["#24594A", "#47816D", "#70A293", "#A0BEB2", "#CBDACF"])
    fig.update_yaxes(tickformat=".0%")
    st.plotly_chart(_theme(fig, height=310), width="stretch", config={"displayModeBar": False}, key="competitor-mix")
