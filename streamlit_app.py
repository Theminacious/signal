"""Hosted synthetic-only entrypoint for Streamlit Community Cloud."""

import os
import runpy
from pathlib import Path

os.environ["SIGNAL_PUBLIC_DEMO"] = "1"
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GOOGLE_API_KEY", None)

runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__")
