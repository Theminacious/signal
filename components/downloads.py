"""Deliver exports inside the owning Streamlit session without a file-serving route."""

from base64 import b64encode
from collections.abc import Callable
from secrets import token_hex

import streamlit as st

MAX_EXPORT_BYTES = 36 * 1024 * 1024

_transfer = st.components.v2.component(
    "signal_session_download",
    html='<button type="button">Save prepared file</button><span role="status"></span>',
    css="""
        button { padding: .35rem .7rem; border: 1px solid var(--st-border-color, #DBE3D9);
                 border-radius: 6px; background: transparent; color: var(--st-text-color, #172620);
                 cursor: pointer; font: inherit; }
        span { margin-left: .5rem; font-size: .8rem; }
    """,
    js="""
        export default function ({data, parentElement}) {
            const button = parentElement.querySelector("button");
            const status = parentElement.querySelector("span");
            if (!data) return;
            const save = () => {
                const binary = atob(data.content);
                const bytes = Uint8Array.from(binary, character => character.charCodeAt(0));
                const url = URL.createObjectURL(new Blob([bytes], {type: data.mime}));
                const link = document.createElement("a");
                link.href = url;
                link.download = data.filename;
                document.body.appendChild(link);
                link.click();
                link.remove();
                URL.revokeObjectURL(url);
                status.textContent = "Download requested";
            };
            button.onclick = save;
            if (button.dataset.transfer !== data.transfer) {
                button.dataset.transfer = data.transfer;
                save();
            }
        }
    """,
)


def session_download(
    label: str,
    payload: bytes | str | Callable[[], bytes | str],
    filename: str,
    mime: str,
    *,
    key: str,
    type: str = "secondary",
    width: str = "content",
    disabled: bool = False,
):
    """Serialize an export once, in response to a button event on this session."""
    cache_threshold = st.get_option("global.minCachedMessageSize")
    message_ceiling = st.get_option("server.maxMessageSize") * 1024 * 1024
    if cache_threshold <= message_ceiling or st.get_option("server.enableAgentApi"):
        st.caption("Session downloads require SIGNAL’s local Streamlit configuration. Start the app from its project folder.")
        return
    if not st.button(label, key=key, type=type, width=width, disabled=disabled):
        return
    data = payload() if callable(payload) else payload
    content = data.encode("utf-8") if isinstance(data, str) else data
    if len(content) > MAX_EXPORT_BYTES:
        st.warning("This export exceeds 36 MB. Narrow the evidence group or dataset and try again.")
        return
    # The static component receives these values as WebSocket data. No user text
    # is interpolated into HTML or JavaScript and no HTTP file handle is registered.
    _transfer(data={
        "content": b64encode(content).decode("ascii"),
        "filename": filename,
        "mime": mime,
        "transfer": token_hex(8),
    }, key=f"transfer-{key}")
