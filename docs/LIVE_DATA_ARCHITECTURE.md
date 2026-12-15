# Live data architecture

`live_data.config` loads server credentials. `MetaBusinessDiscovery` uses a fixed Graph endpoint, cursor validation, and typed snapshot records. A live run accepts one to six normalized profiles, fetches up to two profiles concurrently, and reports each status. It uses at most ten pages per profile and 64 outbound attempts per batch provider instance. Each batch page requests ten or 25 posts, with an eight-second socket timeout. Date filtering is performed on publication days in UTC. Date selection supports up to 90 inclusive days. If observed publication timestamps are descending and all known, the collector stops when it sees a post older than the selected window. It labels that result as an observed boundary. A duplicate-only page, repeated cursor, malformed page, or resource cap ends collection with diagnostic coverage. Transient transport and selected HTTP 5xx failures get two exponential retries in batch mode. Throttles stop requests and report the applicable wait, including across dashboard refreshes using the same token in the same process.

The reusable provider caches successful results for five minutes in its own process memory. The dashboard can reuse a matching successful run for five minutes in the current session. A forced refresh creates a fresh provider. Cache and request accounting are scoped to the instance. Cooldowns are process-local. Collection remains manually initiated.

`live_data.market` adapts each snapshot to the existing `Source` and `prepare` pipeline. Deterministic metrics use `core.metrics` and attach collection evidence. Live-specific tables require both public interaction components. Captions, tags and verified permalinks feed thematic grouping and the briefing. Optional Gemini maps questions to a closed set of deterministic analyses. The original uploaded-data planner is preserved.

`components.live_market` holds the current run in its Streamlit session and exports using the existing report generator, formula-neutralized CSV and session-bound downloads. Opt-in SQLite history stores normalized snapshots for the local operator. The hosted demo cannot load Live Mode.

## Implementation sequence

1. Preserve the upload baseline and verify credential loading and calling-account checks.
2. Extend Business Discovery collection and test pagination, response validation, and bounded partial failures.
3. Adapt public records into SIGNAL analytics, then build benchmarking, content evidence, and briefing.
4. Add optional local snapshots, the gated dashboard, and session-bound exports.
5. Run fixture and browser regressions. Complete Meta acceptance separately with a scoped local token before assessing private deployment.
