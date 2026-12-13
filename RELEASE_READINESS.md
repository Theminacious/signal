# SIGNAL Release Readiness

**Date:** 13 December 2026 (IST)  
**Scope:** Personal productivity audit & analysis assistant (single-user local workspace + synthetic-only public demo)

## 1. Release Blocker Resolution Status

| Blocker | Status | Verification Evidence |
| --- | --- | --- |
| **A. Export confidentiality** | **Resolved** | `st.download_button` removed codebase-wide; `components/downloads.py` delivers exports exclusively over the owning session's WebSocket to a client-side `Blob` URL (`URL.createObjectURL` + immediate `URL.revokeObjectURL`). `.streamlit/config.toml` sets `minCachedMessageSize = 250000000.0`, `enableAgentApi = false`, `disconnectedSessionTTL = 0`, `address = "127.0.0.1"`. Chrome two-context verification (`tests/browser_release.py`, `output/release/browser-regression.json`) recorded `private_http_export_requests: 0` and confirmed none of the 8 export types were readable from a sibling tab, a second browser context, or after owner close. |
| **B. Custom investigation accuracy** | **Resolved** | Added validated `InvestigationSpec` (`core/scope.py`), deterministic planner (`core/planner.py`), editable scope preview (`components/investigation.py`), and scoped execution (`core/workspace.py`, `core/investigator.py`). Verified both via `pytest` (`tests/test_release_scope.py`) and Chrome (`tests/browser_release.py`): Winter Drop Instagram Reels reach 7-day request resolves to `Instagram` + `Reel` + `Winter Drop` + `Reach` + `2026-11-08 to 2026-11-14 (last 7 days through latest eligible date 2026-11-14)`, matching 14 records and ranking top 10 by reach across evidence, charts, and Markdown/PDF reports. Unsupported constraints (e.g., forecast, CPA, unknown filters/regions) surface explicit limitations and disable execution rather than running unrelated rules. |
| **C. Date interpretation** | **Resolved** | Added `core/dates.py` and explicit confirmation UI (`components/data_workspace.py`). Ambiguous numeric dates (both components `<= 12` and distinct) are masked (`NaT`) and block audit execution (`ScopeError` + disabled run button) until the user previews and confirms `Day first · DD/MM/YYYY`, `Month first · MM/DD/YYYY`, `ISO`, `Excel` (respecting workbook 1900/1904 epoch), or explicit exclusion. Verified via pytest (`tests/test_release_scope.py`) and Chrome (`quality-edge-cases.csv` resolving to `01 Nov 2026 – 14 Nov 2026` after day-first confirmation). |

## 2. Verification Summary

- **Automated test suite:** `.venv/bin/python -m pytest -q` → **67 passed, 0 failed** (5 `SwigPy*` deprecation warnings from ReportLab/PyMuPDF wrapper).
- **Chrome E2E regression (`tests/browser_release.py`):** Passed in Chrome `158.0.8127.109` against local workspace (`http://127.0.0.1:8501`) and public synthetic tunnel (`https://impacts-hiring-favourites-couple.trycloudflare.com`).
- **Additional Chrome UI & mobile checks (`output/release/ui-checks.json`):** Verified landing, one-click synthetic demo, Overview + Executive action plan, Findings + Evidence explorer, Content DNA, Competitor Intelligence, Audience Intelligence, Unsupported objective handling, Reports, and 390 px mobile layout with `0` page errors and `false` horizontal overflow.
- **Independent CSV recalculations:** Verified against `samples/brand_performance.csv`:
  - Aggregate headline: Prior 30d (`2025-05-01` to `2025-05-30`, 35 posts, 13,584 engagements, mean 388.11) vs Current 30d (`2025-05-31` to `2025-06-29`, 124 posts, 30,862 engagements, mean 248.89) → **+127.2% total engagement, −35.9% per measured post, +254.3% publishing volume**.
  - Campaign gap: `Play Beyond` median 313 (23 posts) vs `Summer Offers` median 110 (65 posts) → **64.9% lower**.
  - Concentration: Top 20 of 194 posts = 29,713 / 62,710 → **47.4% of engagement**.
  - Always On deterioration: Median 375.5 (16 posts) vs 115 (49 posts) → **−69.4%**.
- **Sample PDF:** Regenerated `output/pdf/signal-sample-audit.pdf` (7 pages, 58,420 bytes); inspected all 7 pages visually and verified 0 out-of-bounds text blocks.

## 3. Deployment Separation & Safety

- **Local private workspace (`http://127.0.0.1:8501`):** Bound exclusively to `127.0.0.1` via `--server.address 127.0.0.1`. Supports CSV/XLSX upload, local deterministic analysis, optional Gemini planning/sample review (when user configures `GEMINI_API_KEY` locally and explicitly consents), and session-bound exports.
- **Permanent public synthetic demonstration (`https://signal-audit.streamlit.app/`):** Deployed from `https://github.com/Theminacious/signal` (`main`, entrypoint `streamlit_app.py`) on Streamlit Community Cloud with `SIGNAL_PUBLIC_DEMO=1`. File uploads and Gemini controls are disabled; only bundled fictional datasets (`Aster Mobile`, `Kite Devices`, `Orbit Handsets`) are accessible, and exports remain session-bound `blob:` transfers (`0` server `/media/` export routes).

## 4. Known Limitations & Readiness Assessment

- **Synthetic Demo Readiness:** **Ready.** One-click launch, 17 verified findings, Executive action plan, interactive evidence explorer, and synchronized PDF/Markdown/CSV exports work reliably locally and over the restricted public tunnel.
- **Real-Data Pilot Readiness:** **Ready for guided single-user local pilot** on `127.0.0.1`, subject to the following documented boundaries:
  1. No live social media API connectors or automated scraping; competitor and audience views require supplied CSV/XLSX exports.
  2. No user authentication, RBAC, or multi-tenant server persistence; session state lives in Streamlit memory and clears on session close/restart.
  3. PDF font (`Vera`/`VeraBd`) is optimized for Latin scripts; non-Latin scripts (e.g., Hindi/Devanagari) should be exported as Markdown or CSV.
  4. Audience theme matching uses English keyword rules (with optional opted-in Gemini sample review of up to 20 redacted rows when a local key is configured).
  5. Relative `last N days` scopes anchor on the latest matching date in the selected eligible datasets rather than wall-clock today, displayed explicitly in the scope summary.
