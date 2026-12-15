# SIGNAL

**Turn data into decisions.** SIGNAL is a local audit workspace for marketing teams. It inspects social and campaign exports, runs deterministic investigations, and turns verified findings into experiments and an editable executive report.

## Run locally

Use Python 3.11 or newer. The delivered build was verified with Python 3.13.7, Streamlit 1.68, pandas 3.1, and NumPy 2.5.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

Open [the local workspace](http://127.0.0.1:8501). Choose **Try a sample audit** for a complete audit of Aster Mobile, a fictional smartphone brand. The demo runs without an API key or external service. The [three-minute walkthrough](DEMO.md) and [sample PDF](output/pdf/signal-sample-audit.pdf) use that same data.

## Audit your data

1. In **Manage Data**, upload CSV files or XLSX workbooks. Each worksheet is a separate source. Select its type and confirm or override the mapped fields. Check the original and normalized previews.
2. In **Ask SIGNAL**, describe an objective or choose a question grounded in the loaded data. Review the proposed scope, then run it; templates, source selection, and detailed filters remain available under advanced controls.
3. Open a finding and switch to **Evidence explorer**. Review the exact calculations, eligible sample counts, and source rows. Download the supporting raw records and normalized calculation inputs separately.
4. Use **Content Performance** to compare categories and correct labels. Review **Competitors** and **Audience Feedback** for the supplied benchmark and comment data.
5. In **Reports**, download the default PDF immediately, or customize sections and narrative before exporting the saved PDF or Markdown. Findings and supporting records are also exportable as CSV.

## Data and calculation conventions

- Imports accept UTF-8 or Windows-1252 CSV and XLSX worksheets with a header row. CSV may use commas, semicolons, or tabs. Limits are 12 MB per file, 30 MB and 12 files per import, 50,000 records per dataset, 100,000 records across no more than 24 datasets, 100 columns, and 12 worksheets per workbook.
- Performance rules use post-level rows. Campaign exports need a mapped post ID for per-post analysis. For other performance exports without IDs, a source row is treated as a post and flagged as an assumption. Exact duplicates are excluded. Rows sharing a conflicting ID within the available account and platform fields are excluded until the source is reconciled.
- Dates are normalized to UTC. Use ISO 8601 with an offset for time-of-day analysis. Ambiguous numeric dates (where both day and month are `<= 12` and distinct) are masked and blocked from date-based audits until you preview and explicitly confirm an interpretation (`Day first · DD/MM/YYYY`, `Month first · MM/DD/YYYY`, or exclusion) in **Manage Data → Column mapping**. XLSX formula cells use cached values when available, and serial numbers use the workbook's epoch when `Excel` mode is selected. English-formatted counts support thousands separators and K/M/B suffixes. Import an explicit percent sign or map a header ending in `_pct` or `_percent` when reporting percentages as whole numbers.
- Reported engagement takes precedence when present. Otherwise a consistent set of available fields from likes, comments, shares and saves is added only on complete rows. Summed post reach can count an account more than once. Views, impressions and reach stay separate. An engagement rate is the ratio of engagement sum to denominator sum over matched records with a positive denominator. Reach, impressions and followers are labeled separately.
- Period totals sum observed measurements, while per-post means and medians use measured posts. Windows end at the last observed date, or use the two most recent completed calendar months when requested. Rules check calendar-day volume and totals when month lengths differ. Days without rows can reflect export gaps or days without posts. Actual export completeness remains unverified.
- Cross-platform engagement and competitor metric comparisons require the user to confirm matching definitions. Competitor medians use shared dates within the same platform, with at least 80% valid date coverage per account. Totals and content mix remain scoped to the uploaded sources. Audience themes and sentiment cues use English keywords and support overlapping themes. Common emails, phones, handles and links are masked in the audience view and its export.

### Investigation rules

Rule inputs and relative thresholds are defined in [core/investigator.py](core/investigator.py). These are descriptive decision rules. Confidence labels summarize support and limitations.

| Rule | Requirements and trigger |
| --- | --- |
| Aggregate growth vs. efficiency | At least five measured posts and 80% metric coverage per period, with 80% valid dates overall. Totals and daily totals rise at least 15%, efficiency falls at least 15%, and raw and daily publishing volumes grow. |
| Format, campaign and category effectiveness | At least two groups with five measured posts and 80% metric coverage each. The gap between the highest and lowest medians must reach 15% relative to the higher median. A category uses a source label, manual correction, or keyword classification. |
| Hidden high performers | At least six measured posts with 80% coverage in a platform and/or format peer group. A post must reach 2.5× the median of its other peers. |
| Anomalies | At least 12 measured posts with 80% coverage. A value must lie beyond Q1 − 3×IQR or Q3 + 3×IQR. No flag is issued when IQR is zero. |
| Concentration | At least 12 measured engagement rows with 80% coverage. The leading 10% of posts, rounded up, must account for at least 35% of measured engagement. |
| Publishing patterns | At least seven publishing dates. Two eligible UTC weekdays, six-hour UTC blocks, or cadence groups must differ by 15% in median performance. Minimum group size and coverage also apply. |
| Engagement composition | Usable comparison windows and at least two mapped interaction fields. Both periods require complete fields on at least five posts and 80% of rows. At least one interaction share must shift by eight percentage points. |
| Period deterioration | Usable comparison windows with five measured posts and 80% coverage per period. A median must fall at least 15% from a positive baseline. The result shows qualifying segments where available. |
| Cross-platform efficiency | User confirmation of compatible engagement definitions, two platform groups, at least five measured posts per group, 80% metric coverage, and a 15% median gap. |

The category and competitor views include additional descriptive tables. Statistics are associations in the uploaded records. Paid support, audience size, timing, and creative mix may affect comparison results.

## Optional Gemini planning

Install the [Google Gen AI SDK](https://github.com/googleapis/python-genai) dependencies and configure a key you are authorized to use.

```bash
python -m pip install -r requirements-ai.txt
cp .env.example .env
```

Set `GEMINI_API_KEY` in `.env` or `.streamlit/secrets.toml`. The default is [Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite). Set `GEMINI_MODEL` to select a different available model. Enable **Use Gemini for this investigation** to share the objective and limited finding metadata with Google for plan selection, prioritization, and suggested follow-up checks. SIGNAL validates any returned operation, finding ID, and source evidence ID. A failed request or invalid label response falls back to the corresponding local workflow.

Content Performance and Audience Feedback also offer separate, optional review of up to 20 caption or comment excerpts at a time. Review the redacted excerpts and explicitly consent before sending them. The caption review adds suggestions for uncategorized rows. The audience review summarizes themes from its selected sample. Full uploads and preview tables stay in the application session.

## Development and verification

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m samples.generate_demo_data
python -m reports.generate_sample
```

The demo generator uses a fixed NumPy seed. Uploads are held in Streamlit session memory, and changing the source or a classification invalidates the current audit. Exports (PDF, Markdown, and CSV) are delivered inside the active browser session as client-side Blob downloads via Streamlit's WebSocket component rather than shared `/media/` URLs. A browser refresh that creates a new session, a server restart, or a closed session discards session state. Download the report and supporting records before ending the session.

Enable the private **Live Market Intelligence** workspace with `SIGNAL_PRIVATE_LIVE=1`. Follow the [local setup guide](docs/LIVE_DATA_SETUP.md) to configure the Meta User token and validate access. See the [architecture](docs/LIVE_DATA_ARCHITECTURE.md), [metric definitions](docs/METRIC_DEFINITIONS.md), [feasibility research](docs/LIVE_DATA_FEASIBILITY.md), [privacy and retention](docs/SECURITY_AND_PRIVACY.md), and [deployment readiness](docs/DEPLOYMENT_READINESS.md).

## Public synthetic demo & Streamlit Community Cloud deployment

**Permanent hosted demonstration:** [https://signal-audit.streamlit.app/](https://signal-audit.streamlit.app/)

For hosted public demonstrations, use [streamlit_app.py](streamlit_app.py), which enforces `SIGNAL_PUBLIC_DEMO=1`, strips Gemini API keys from the process environment, disables private file uploads, and disables optional Gemini calls while preserving session-bound Blob exports.

To deploy on **Streamlit Community Cloud**:

1. Connect the GitHub repository (`Theminacious/signal`, `main` branch) at [share.streamlit.io](https://share.streamlit.io/).
2. Set **Main file path** to `streamlit_app.py` and select **Python 3.13** (packages install from `requirements.txt` and configuration loads from [.streamlit/config.toml](.streamlit/config.toml)).
3. In **Advanced settings → Secrets**, add:
   ```toml
   SIGNAL_PUBLIC_DEMO = "1"
   ```
4. Deploy. Keep unrestricted real-data workspaces local (`python -m streamlit run app.py --server.address 127.0.0.1`).

The PDF uses bundled fonts and is optimized for Latin scripts. Use Markdown for full Unicode export when a script is missing from the PDF font. The local private workspace uses an opt-in Instagram connector and local snapshot history. The public synthetic demo is anonymous; the V2.4 hosted live workspace is separately gated behind server-side stakeholder passwords and approval flags. SIGNAL has no scheduled monitoring.

For the private competitive-intelligence walkthrough, see the [stakeholder demonstration guide](docs/STAKEHOLDER_DEMO.md) and [strategy methodology](docs/MARKET_STRATEGY.md).

Start the market-first private workspace with `python -m streamlit run market_app.py --server.address 127.0.0.1`. CSV/Excel audits remain available via the sidebar workspace switcher. See the [private pilot checklist](docs/PRIVATE_PILOT.md) before considering external access.

For the single public Community Cloud app with anonymous demo and gated live mode, see the [V2.4 deployment plan](docs/V24_COMMUNITY_CLOUD.md).
