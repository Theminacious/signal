# SIGNAL implementation checklist

- [x] Inspect the attachments, repository, and Python environment. The four attachments contained the same brief. The repository started empty.
- [x] Create an isolated Python 3.13 environment, select compatible dependency ranges, and generate three reproducible synthetic CSV datasets.
- [x] Implement bounded CSV/XLSX import, independent worksheets, manual mapping, data quality checks, metric definitions, and source-row evidence.
- [x] Implement and test ten requested investigation rules plus category effectiveness, with configurable thresholds and deterministic objective planning.
- [x] Deliver the local Streamlit workflow, editable content classifications, and a browsable evidence explorer with raw and normalized CSV exports.
- [x] Generate editable PDF and Markdown reports, findings CSV, and a six-page sample PDF with a vector comparison chart.
- [x] Add competitor and audience intelligence and optional Gemini planning, follow-up suggestions, and bounded text sample classification.
- [x] Run the automated tests, validate the dependency environment, inspect the sample PDF, and document launch and demo.
- [x] Verify the desktop demo, CSV and multi-sheet XLSX imports, a custom remapping and audit, evidence downloads, and edited PDF and Markdown exports in Chrome. Inspect the mobile overview.

## Verification

- Python 3.13.7 and Streamlit 1.68 were tested. The Pytest suite passed all 67 tests, with five deprecation warnings from the PDF renderer's native wrapper.
- The demo reproduced the three checked-in datasets and generated 17 findings from 489 records, including the aggregate-growth headline (`+127.2%` total engagement vs `-35.9%` per measured post) and supporting CSV.
- The regenerated sample PDF (`output/pdf/signal-sample-audit.pdf`, 7 pages) was rendered and visually inspected across all pages with zero out-of-bounds text blocks.
- Gemini request configuration, response validation, caching, and fallback were checked with mocked transport. Live authentication and service behavior require an authorized credential. The local workflow needs no credential.
- Cross-session export isolation, custom scoped investigation (`Instagram` / `Reel` / `Winter Drop` / `Reach` / `7-day lookback`), date confirmation (`quality-edge-cases.csv`), mobile responsiveness (390 px), and the public synthetic-only Cloudflare demo were verified in Chrome.

## Deferred

- Shared multi-user authentication, persistent audit history, and server-side RBAC.
- Live platform integrations, automated scraping, and scheduled competitor monitoring.
- Free-form AI-written analysis. The optional AI features use validated labels, operation names, finding IDs, and follow-up checks.

## Release hardening

- [x] Remove Signal export payloads from Streamlit's shared HTTP media route and verify isolation in Chrome.
- [x] Add editable, validated investigation scope with exact filter and metric enforcement.
- [x] Add explicit per-source date interpretation, preview, confirmation, and regression coverage.
- [x] Add evidence-linked decisions to the executive overview and report.
- [x] Verify the existing synthetic tunnel, inspect the release PDF, and publish release readiness.
