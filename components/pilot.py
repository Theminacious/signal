"""Streamlit OIDC gate for the invite-only pilot."""

import os

import streamlit as st

from live_data.workspace import workspace_owner


def require_pilot_access():
    if (os.getenv("SIGNAL_PILOT_META_APPROVED") != "1"
            or not os.getenv("SIGNAL_PILOT_ISSUER") or not os.getenv("SIGNAL_PILOT_SUBJECT")):
        st.error("The private pilot is closed. Meta approval and stakeholder access must be configured.")
        st.stop()
    try:
        signed_in = st.user.is_logged_in
    except (AttributeError, RuntimeError):
        st.error("The pilot identity provider is unavailable.")
        st.stop()
    if not signed_in:
        st.title("SIGNAL private pilot")
        st.caption("Use your invited account to open the market workspace.")
        if st.button("Sign in", type="primary"):
            try:
                st.login()
            except Exception:
                st.error("Sign-in is unavailable. Contact the pilot owner.")
        st.stop()
    try:
        workspace_owner()
    except PermissionError:
        st.error("This identity is not invited or its session has expired.")
        if st.button("Sign out"):
            st.logout()
        st.stop()
