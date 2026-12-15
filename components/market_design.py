"""Private market workspace styles and small UI primitives."""

from html import escape

import streamlit as st

_STYLES = """
<style>
body:has(.st-key-market_shell) {
  --signal-market-muted: color-mix(in srgb, currentColor 83%, transparent);
  --signal-market-line: color-mix(in srgb, currentColor 20%, transparent);
  --signal-market-surface: color-mix(in srgb, currentColor 5%, transparent);
}
body:has(.st-key-market_shell) [data-testid="stHeader"],
body:has(.st-key-market_shell) [data-testid="stSidebar"] {background:inherit}
body:has(.st-key-market_shell) .brand-descriptor {color:var(--signal-market-muted)}
body:has(.st-key-market_shell) [data-testid="stMainBlockContainer"] {padding-top:3.8rem}
.st-key-market_shell h1,.st-key-market_shell h2,.st-key-market_shell h3 {color:inherit}
.st-key-market_shell [data-testid="stCaptionContainer"] p {color:var(--signal-market-muted);opacity:1}
.st-key-market_shell [data-testid="stMetric"] {border-color:var(--signal-market-line)}
.st-key-market_shell [data-testid="stMetricValue"], .st-key-market_shell [data-testid="stText"] {overflow-wrap:anywhere}
.st-key-market_shell [data-testid="stExpander"] details {background:transparent;border-color:var(--signal-market-line)}
.st-key-market_setup {max-width:42rem; width:100%}
body:has(.st-key-market_shell) [data-testid="stSidebar"] [role="radiogroup"],
body:has(.st-key-market_shell) [data-testid="stSidebar"] [data-testid="stRadioOption"] {width:100%}
body:has(.st-key-market_shell) [data-testid="stSidebar"] [data-testid="stRadioOption"]
  > div > div:first-child:not([data-testid="stMarkdownContainer"]) {display:none}
body:has(.st-key-market_shell) [data-testid="stSidebar"] [role="radiogroup"] label:hover {
    background:var(--signal-market-surface);
}
body:has(.st-key-market_shell) [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
    background:var(--signal-market-surface); border-color:var(--signal-market-line); font-weight:700;
}
body:has(.st-key-market_shell) [data-testid="stSidebar"] [role="radiogroup"] label:has(input:focus-visible) {
    outline:2px solid currentColor; outline-offset:-2px;
}
.signal-format {background:var(--signal-market-surface);color:inherit;border:1px solid var(--signal-market-line);
 padding:.65rem .75rem; font-weight:650; display:flex; align-items:center; gap:.55rem; border-radius:6px;}
.signal-format .material-symbols-rounded {font-family:'Material Symbols Rounded';font-size:1.25rem}
.signal-header {padding-bottom:.75rem;border-bottom:1px solid var(--signal-market-line)}
.signal-header strong {font-size:1rem;color:inherit}
.signal-header p {color:var(--signal-market-muted);margin:.25rem 0 0;font-size:.85rem}
@media (max-width:760px) {
  body:has(.st-key-market_shell) [data-testid="stMainBlockContainer"] {padding:3rem 1rem 2rem}
  .st-key-market_shell [data-testid="stHorizontalBlock"] {flex-wrap:wrap}
  .st-key-market_shell [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
    min-width:min(100%, 180px); flex-basis:min(100%, 180px);
  }
  .st-key-market_shell h1 {font-size:1.85rem}
}
</style>
"""


def styles():
    st.html(_STYLES)


def header(label, period, freshness):
    st.html('<div class="signal-header"><strong>' + escape(label) + '</strong><p>'
            + escape(f"{period} · Updated {freshness}") + "</p></div>")


def heading(title, description):
    st.title(title)
    st.caption(description)


def format_placeholder(fmt):
    label = fmt if fmt in {"Reel", "Carousel", "Image", "Video"} else "Instagram post"
    icon = {"Reel": "movie", "Carousel": "collections", "Image": "image", "Video": "videocam"}.get(
        label, "article"
    )
    st.html(f'<div class="signal-format"><span class="material-symbols-rounded" aria-hidden="true">{icon}</span>{label}</div>')
