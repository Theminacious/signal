"""One Community Cloud application with an anonymous demo and a gated live workspace."""

from collections.abc import Mapping
from dataclasses import asdict
import runpy
from pathlib import Path

import streamlit as st

from live_data import ProviderError
from live_data import auth as hosted_auth
from live_data.hosted import hosted_render

try:
    config = st.secrets.get("signal_cloud", {})
except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
    config = {}

if not isinstance(config, Mapping):
    config = {}

try:
    auth_config = st.secrets.get("signal_auth", {})
except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
    auth_config = {}
if not isinstance(auth_config, Mapping):
    auth_config = {}

if st.session_state.pop("_signal_auth_clear_form", False):
    st.session_state.pop("_signal_login_username", None)
    st.session_state.pop("_signal_login_password", None)
login_error = st.session_state.pop("_signal_auth_error", None)
ready = hosted_auth.auth_ready(config, auth_config)
auth_session = st.session_state.get("_signal_auth_session")
authenticated = hosted_auth.authorized_session(config, auth_config, auth_session)
if auth_session and not authenticated:
    st.session_state.clear()
    auth_session = None
previous = st.session_state.get("_signal_live_owner")
requested = st.session_state.get("_signal_live_requested", False)
access = authenticated if requested else None
if previous and (not access or previous != access.owner):
    st.session_state.clear()
    authenticated = None
    access = None

def switch(live):
    session = st.session_state.get("_signal_auth_session")
    st.session_state.clear()
    if session:
        st.session_state["_signal_auth_session"] = session
    st.session_state["_signal_live_requested"] = live

def logout():
    st.session_state.clear()

with st.sidebar:
    if access:
        st.session_state["_signal_live_owner"] = access.owner
        st.button("Public Demo Mode", on_click=switch, args=(False,))
        st.button("Sign out", on_click=logout)
    elif authenticated:
        st.button("Live Market Intelligence Mode", on_click=switch, args=(True,))
        st.button("Sign out", on_click=logout)
    elif ready:
        with st.form("signal-stakeholder-login"):
            st.text_input("Stakeholder username", key="_signal_login_username", max_chars=64)
            st.text_input("Password", type="password", key="_signal_login_password", max_chars=1024)
            submitted = st.form_submit_button("Sign in", type="primary")
        if login_error:
            st.error(login_error)
        if submitted:
            try:
                session = hosted_auth.authenticate_password(
                    config, auth_config, st.session_state.get("_signal_login_username", ""),
                    st.session_state.get("_signal_login_password", ""),
                    hosted_auth.LoginAttemptStore(config["database_url"]),
                )
            except ProviderError as error:
                st.session_state["_signal_auth_error"] = str(error)
                st.session_state["_signal_auth_clear_form"] = True
                st.rerun()
            if session:
                st.session_state["_signal_auth_session"] = asdict(session)
                st.session_state["_signal_auth_clear_form"] = True
            else:
                st.session_state["_signal_auth_error"] = "Sign-in failed or is temporarily locked. Try again later."
                st.session_state["_signal_auth_clear_form"] = True
            st.rerun()
    else:
        st.caption("Public Demo Mode · live access disabled until Meta approval and security review")

with hosted_render(config, access):
    runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__",
                   init_globals={"_SIGNAL_HOSTED_DEMO": access is None})
