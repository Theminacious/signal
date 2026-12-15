"""Market-first local and approved pilot entrypoint."""

import os
import runpy
from pathlib import Path

from dotenv import load_dotenv
import streamlit as st

if os.getenv("SIGNAL_PUBLIC_DEMO") != "1":
    load_dotenv(Path(__file__).with_name(".env"))
    if os.getenv("SIGNAL_PRIVATE_PILOT") != "1" and st.get_option("server.address") not in (
        "127.0.0.1", "::1", "localhost"
    ):
        st.error("Launch the private market workspace on the loopback address.")
        st.stop()
    os.environ["SIGNAL_PRIVATE_LIVE"] = "1"
    os.environ["SIGNAL_MARKET_HOME"] = "1"

runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__")
