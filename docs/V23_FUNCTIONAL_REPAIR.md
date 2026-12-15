# V2.3 functional repair evidence

## Running application

The inspected listener on 127.0.0.1:8501 was PID 23014, launched with market_app.py and the requested loopback flag from the SIGNAL repository. The older listener on port 8767 was a separate synthetic-demo process. Both listeners were left alone. The initial fresh Chrome probe against port 8501 reproduced the silent route to onboarding when Competitors was selected without data. It also confirmed the Infinix account and recorded no browser errors for that probe. The CLI credential check passed. The user-owned terminal streams were attached to a terminal device. Verification of later server output used a test process the browser runner owned.

## Corrections

- Data-dependent destinations now explain why collection is needed and offer a button to return to setup.
- Settings deselects the prior navigation item, so selecting the previously active Market Pulse works. Setup drafts survive navigation. Explicit widget defaults restore text values and the saved post limit when the form remounts.
- The period controls use direct choices. Chrome had reproduced a dropdown that closed during the click. Exports now serve as a check on the actual selected window and the post limit. Custom date validation applies to saving and collecting.
- Refresh uses the displayed run's selection and usernames. Saved preferences still govern the next analysis. A successful refresh starts a new run and bypasses the brief reuse cache.
- Onboarding fields are capped at a readable width. Market surfaces use the active text and theme colors. Sidebar labels retain radio semantics and keyboard focus while using a distinct active-row treatment.
- Browser reload and process restart restore persisted preferences. In-memory results are session-bound. Market History can reopen snapshots that the operator elected to retain.

The dark-theme browser check measured an 18.1:1 onboarding heading contrast ratio with the test theme and a desktop input width below 680 pixels. The initial screenshot from port 8501 captured the transient loading state. The prior settled onboarding screenshot is also retained for comparison.

## Chrome acceptance on 15 December 2026 (IST)

This pass started with a fresh browser context, a new empty workspace directory, and real Meta collection. It never seeded results or session state. The explicitly retained collection reopened after restart was collected earlier in this same walkthrough.

| Control | Observed outcome |
| --- | --- |
| Verify Instagram account | Returned the verified Infinix India identity. |
| Smartphone preset and competitor edits | Preset filled all five official URLs. Removing and re-adding one changed the field as expected. |
| Analysis period and Save workspace preferences | Set and persisted seven days, then set and persisted 30 days separately. |
| Analyze my market | Seven days returned six profiles and 47 posts in six requests, 4.47 seconds. Thirty days returned six profiles and 132 posts in eight requests, 6.78 seconds. The exported date ranges and 100-post per-brand cap matched the controls. |
| Refresh data | Returned a new run ID and six API requests in 3.13 seconds for the current seven-day scope after a 30-day preference had been saved. |
| Market Pulse | Showed the measured six-brand collection after each analysis. Before collection, data-dependent navigation displayed a setup action. |
| Competitors | Rendered an engagement chart and the selected profile’s observed publishing rate. |
| Campaigns | Selecting a candidate rendered its observed posting timeline. |
| Content Explorer | Gallery provided an original Instagram permalink. The caption filter reduced the result count and retained matching posts. |
| Product Intelligence | Feature comparison rendered the collected comparison matrix. |
| Opportunities and Content Studio | An opportunity opened Studio. Studio generated a draft for the entered product. |
| Ask SIGNAL | Answered a calendar-scoped Samsung product question with collected evidence. |
| Market History | Compared snapshots retained during this pass and reopened one after restart. |
| Reports | Downloaded two valid PDFs and a JSON export with the correct 30-day run ID and six profiles. |
| Settings and help | Returning to Market Pulse preserved the unsaved draft. Reopening Settings after analysis restored the correct brand and competitor fields. |
| Workspace switch | Reached the audit controls and returned to market setup. |
| Browser refresh and server restart | Saved watchlist and period returned. The restart check reopened a deliberately retained live collection. |

The 30-day overview settled 8.40 seconds after submission. The scripted walkthrough took 41.97 seconds including both periods, a refresh and the report workflow. This does not measure reading or decision time. Market Pulse showed no page-level horizontal overflow at 1440, 1280, 1024, 768 or 390 pixels. The Chrome log includes expected connection refusals across deliberate test-server shutdown. It showed a working market workspace again after the restart.

The ignored directory output/private/live-v23-repair contains screenshots, PDFs and the browser outcome log. The opt-in regression entrypoint is tests/browser_market_repair.py.

The ordinary suite passed 128 tests with the opt-in network test skipped. The explicit credential check and the browser's fresh Meta collections passed. The Chrome upload audit, isolated session exports and protected synthetic workspace regression passed after the market walkthrough. The unapproved pilot remained closed.
