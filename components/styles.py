"""SIGNAL's Streamlit theme and presentation helpers."""

from html import escape

import streamlit as st

CSS = """
<style>
:root { --signal-ink: #172620; --signal-muted: #506157; --signal-accent: #24594A;
        --signal-border: #DBE3D9; --signal-surface: #FFFFFF; }
[data-testid="stHeader"] { background: rgba(247,248,245,.94); }
[data-testid="stMainBlockContainer"] { max-width: 1220px; padding: 4.35rem 2.7rem 4rem; }
[data-testid="stSidebar"] { background: #EFF2EC; border-right: 1px solid var(--signal-border);
    min-width: 233px; }
[data-testid="stSidebar"][aria-expanded="false"] { min-width: 0; }
[data-testid="stSidebarContent"] { padding: .75rem .85rem; }
[data-testid="stSidebar"] section[data-testid="stSidebarUserContent"] { padding-top: 1.15rem; }
[data-testid="stSidebar"] [role="radiogroup"] { gap: .22rem; align-items: stretch; }
[data-testid="stSidebar"] [role="radiogroup"] label { display: flex; margin: 0; padding: .42rem .62rem;
    min-height: 39px; width: 100%; border: 1px solid transparent; border-radius: 7px; }
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background: #E5EBE2; }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
    background: #FFFFFF; border-color: #D8E2D7; box-shadow: 0 1px 2px #1237230b; }
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child { margin-right: .48rem; }
[data-testid="stSidebar"] [role="radiogroup"] p { font-size: .89rem; }
.brand-lockup { display: flex; gap: .7rem; align-items: center; padding: .4rem .34rem .75rem; }
.brand-mark { width: 35px; height: 35px; background: #24594A; border-radius: 9px;
    display: flex; gap: 3px; align-items: end; justify-content: center; padding-bottom: 9px; }
.brand-mark i { width: 3px; border-radius: 4px; background: #fff; display: block; }
.brand-mark i:nth-child(1) { height: 6px; }
.brand-mark i:nth-child(2) { height: 10px; }
.brand-mark i:nth-child(3) { height: 14px; }
.brand-mark i:nth-child(4) { height: 17px; }
.brand-name { font-size: 1.13rem; line-height: 1.08; font-weight: 790; letter-spacing: .105em; }
.brand-descriptor { font-size: .71rem; color: var(--signal-muted); margin-top: .21rem; }
.sidebar-label { color: var(--signal-muted); font-size: .68rem; font-weight: 720;
    text-transform: uppercase; letter-spacing: .14em; padding: .35rem .42rem .05rem; }
.sidebar-foot { color: var(--signal-muted); font-size: .76rem; margin: .25rem .4rem; line-height: 1.5; }
.sidebar-foot strong { color: var(--signal-ink); }
.sidebar-foot i { display: inline-block; width: 6px; height: 6px; border-radius: 50%;
    background: #3B8065; margin-right: .34rem; margin-bottom: .09rem; }
.signal-kicker { color: var(--signal-accent); font-size: .68rem; letter-spacing: .13em;
    text-transform: uppercase; font-weight: 750; margin: .15rem 0 .55rem;
    display: flex; align-items: center; gap: .45rem; }
.signal-kicker:before { content: ""; display: inline-block; width: 14px; height: 1px; background: #719383; }
.signal-page { margin: .4rem 0 .9rem; }
.signal-page h1 { font-family: inherit; font-weight: 760; font-size: clamp(2rem,4vw,3rem);
    letter-spacing: -.047em; padding: 0; margin: 0; line-height: 1.08; color: var(--signal-ink); }
.signal-page p { color: var(--signal-muted); margin: .62rem 0 0; max-width: 690px; line-height: 1.6; font-size: .98rem; }
.st-key-welcome { background: #E9F0E7; border: 1px solid #D8E5D8; border-radius: 16px;
    padding: 1.9rem 2rem 1.6rem; overflow: hidden; position: relative; }
.st-key-welcome:after { content: ""; position: absolute; pointer-events: none; width: 315px; height: 315px;
    right: -75px; top: -105px; border-radius: 50%; border: 1px solid #CDDECF;
    box-shadow: 0 0 0 24px #E9F0E7, 0 0 0 25px #D2E2D3, 0 0 0 50px #E9F0E7,
    0 0 0 51px #D8E6D8, 0 0 0 78px #E9F0E7, 0 0 0 79px #DDE9DD; }
.st-key-welcome > div { position: relative; z-index: 1; }
.st-key-welcome .signal-page h1 { font-size: clamp(2.25rem,5.4vw,4.05rem); max-width: 740px; }
.st-key-welcome .signal-page { margin: 0; }
.st-key-welcome .signal-page p { max-width: 490px; color: #3F5549; }
[data-testid="stVerticalBlockBorderWrapper"] > div { border-color: var(--signal-border); }
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlock"] { border-radius: 11px; }
.signal-section { font-size: 1.21rem; letter-spacing: -.026em; font-weight: 700; margin: .3rem 0 .05rem; }
.signal-card-title { color: var(--signal-ink); font-weight: 700; font-size: 1.03rem; margin: .1rem 0 .28rem; }
.signal-copy { color: var(--signal-muted); font-size: .88rem; line-height: 1.55; margin: .25rem 0 .3rem; }
.signal-meta { color: var(--signal-muted); font-size: .74rem; line-height: 1.5; }
.signal-rule { display: inline-flex; margin: 0 .4rem .15rem 0; padding: .11rem .5rem;
    background: #E7EFE7; border: 1px solid #D7E4D7; border-radius: 999px;
    color: #2A4F40; font-weight: 660; font-size: .70rem; }
.signal-rule.high { background: #E2EBE1; border-color: #C6D8C9; color: #204B36; }
.signal-summary { background: #E9F0E7; border: 1px solid #D8E5D8; border-left: 4px solid #24594A;
    border-radius: 10px; padding: 1.05rem 1.25rem; margin: .1rem 0 .27rem; }
.signal-summary p { font-size: .96rem; line-height: 1.58; margin: .35rem 0 0; }
.signal-summary .signal-section { margin: 0; }
.signal-stat { min-height: 96px; padding: .84rem .94rem; background: #fff;
    border: 1px solid var(--signal-border); border-radius: 10px; }
.signal-stat span { color: var(--signal-muted); font-size: .77rem; font-weight: 620; }
.signal-stat strong { display: block; font-size: 1.85rem; font-weight: 720; line-height: 1.17;
    margin: .23rem 0 .17rem; letter-spacing: -.04em; }
.signal-stat small { font-size: .71rem; color: var(--signal-muted); }
.signal-steps { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); border: 1px solid var(--signal-border);
    background: #fff; border-radius: 11px; }
.signal-steps div { padding: .98rem 1rem; border-right: 1px solid var(--signal-border); }
.signal-steps div:last-child { border-right: 0; }
.signal-steps strong, .signal-steps span { display: block; }
.signal-steps strong { font-size: .86rem; margin-bottom: .22rem; }
.signal-steps span { font-size: .78rem; color: var(--signal-muted); line-height: 1.5; }
[data-testid="stExpander"] details { background: #fff; border: 1px solid var(--signal-border); border-radius: 8px; }
[data-testid="stDataFrame"] { border-radius: 8px; }
.stButton button, .stDownloadButton button, [data-testid="stFormSubmitButton"] button { font-weight: 620; border-radius: 7px; }
@media (max-width: 750px) {
  [data-testid="stMainBlockContainer"] { padding: 3.85rem 1.05rem 2.6rem; }
  .st-key-welcome { padding: 1.25rem; }
  .st-key-welcome:after { right: -205px; opacity: .6; }
  .signal-steps { grid-template-columns: 1fr; }
  .signal-steps div { border: 0; border-bottom: 1px solid var(--signal-border); }
  .signal-steps div:last-child { border: 0; }
}
</style>
"""


def inject():
    st.html(CSS)


def page(title, description, kicker=None):
    label = f'<div class="signal-kicker">{escape(kicker)}</div>' if kicker else ""
    st.html(f'<header class="signal-page">{label}<h1>{escape(title)}</h1><p>{escape(description)}</p></header>')


def section(title):
    st.html(f'<h2 class="signal-section">{escape(title)}</h2>')


def stat(label, value, help_text=""):
    st.html(f'<div class="signal-stat"><span>{escape(label)}</span><strong>{escape(str(value))}</strong>'
            f'<small>{escape(help_text)}</small></div>')


def copy(text):
    st.html(f'<p class="signal-copy">{escape(text)}</p>')
