# Synthetic review pack

**SIGNAL · Synthetic demonstration**

## Audit objective

Run a full audit of performance, content, competitors and audience.

## Executive summary

REVIEW-TEXT-46. The audit is descriptive. निवेश समीक्षा.

## Dataset coverage

3 sources. 489 imported records and 489 usable records.

| Source | Type | Imported | Usable | Coverage (UTC) |
| --- | --- | --- | --- | --- |
| brand_performance.csv | Brand performance | 194 | 194 | 2025-04-01 to 2025-06-29 |
| competitor_performance.csv | Competitor performance | 165 | 165 | 2025-04-01 to 2025-06-29 |
| audience_comments.csv | Audience comments | 130 | 130 | 2025-04-01 to 2025-06-29 |

## Key performance indicators

brand_performance.csv. Engagement definition: likes + comments + shares + saves. Totals and row statistics use available measurements. Observed publishing frequency averaged 15.1 dated posts per calendar week.

| Metric | Total | Mean per row | Median per row | Rows | Coverage |
| --- | --- | --- | --- | --- | --- |
| Engagement | 62,710 | 323.25 | 145.5 | 194 | 100% |
| Reach | 1,461,803 | 7,535.07 | 3,747 | 194 | 100% |
| Impressions | 1,917,047 | 9,881.69 | 4,708.5 | 194 | 100% |
| Shares | 6,003 | 30.94 | 12 | 194 | 100% |
| Saves | 3,670 | 18.92 | 7 | 194 | 100% |

## Priority findings

Engagement rose while efficiency fell | High
Total engagement rose 127.2%, while engagement per measured post fell 35.9%. Publishing volume rose 254.3%.
Higher publishing volume coincided with lower yield per post and may obscure declining content efficiency.
brand_performance.csv · 2025-05-01 to 2025-05-30 vs 2025-05-31 to 2025-06-29 (UTC) · 159 supporting rows · Directional.

Summer Offers trailed on median engagement | High
Play Beyond had median engagement of 313 (23 measured posts). Summer Offers had 110 (65 posts), 64.9% lower.
Compare the totals against publishing volumes before reallocating campaign resources.
brand_performance.csv · All usable rows · 194 supporting rows · Directional.

Median engagement declined across the comparison windows | High
Median engagement fell 69.3% from 374 to 115. Within Always On, the measured median declined 69.4%.
A declining median signals weaker typical performance. Segment trends are descriptive alongside the overall median.
brand_performance.csv · 2025-05-01 to 2025-05-30 vs 2025-05-31 to 2025-06-29 (UTC) · 159 supporting rows · Directional.

Unusual engagement observations warrant review | Medium
11 of 194 measured posts fell beyond the outer IQR fences for engagement.
An extreme value can reflect exceptional distribution or an export issue. Source context is needed.
brand_performance.csv · All usable rows · 194 supporting rows · Directional.

Gaming led category comparisons on median shares | Medium
Gaming had median shares of 23 (23 measured posts). Educational content had 8 (27 posts), 65.2% lower.
The difference is descriptive and can help choose what to test within the same context.
brand_performance.csv · All usable rows · 194 supporting rows · Directional.

Engagement is concentrated in a small share of posts | Medium
The leading 20 of 194 measured posts accounted for 47.4% of engagement.
A few successful posts may make overall totals volatile. Track typical performance alongside totals.
brand_performance.csv · All usable rows · 194 supporting rows · Directional.

## Supporting evidence

E-aggregate-ec9935a720d8c8fa
Total sums observed values. Per post = total ÷ posts with the metric. Change = (current − prior) ÷ prior. Publishing volume counts all dated rows in each window. Daily totals and volume are checked when the periods differ in calendar length. Engagement definition for this source: likes + comments + shares + saves.

E-campaign-ec9935a720d8c8fa
Median is the middle measured value per group. Gap = (higher median − lower median) ÷ higher median. Totals cover measured rows only. Engagement definition for this source: likes + comments + shares + saves.

E-deterioration-ec9935a720d8c8fa
Compare medians per measured post. Relative change = (current median − prior median) ÷ prior median. Segment rows use the same sample and coverage checks as the headline comparison. Engagement definition for this source: likes + comments + shares + saves.

Tables show up to five rows per finding. The investigation includes full evidence and source-row exports.

Engagement rose while efficiency fell · E-aggregate-ec9935a720d8c8fa

| Period | Published | Metric rows | Total | Per post | Median |
| --- | --- | --- | --- | --- | --- |
| 2025-05-01 to 2025-05-30 | 35 | 35 | 13,584 | 388.11 | 374 |
| 2025-05-31 to 2025-06-29 | 124 | 124 | 30,862 | 248.89 | 115 |

Summer Offers trailed on median engagement · E-campaign-ec9935a720d8c8fa

| Group | Rows | Published | Median | Mean | Total |
| --- | --- | --- | --- | --- | --- |
| Play Beyond | 23 | 23 | 313 | 465.39 | 10,704 |
| Nova Launch | 31 | 31 | 209 | 382.97 | 11,872 |
| Always On | 75 | 75 | 141 | 308.8 | 23,160 |
| Summer Offers | 65 | 65 | 110 | 261.14 | 16,974 |

Median engagement declined across the comparison windows · E-deterioration-ec9935a720d8c8fa

| Period | Published | Metric rows | Total | Per post | Median |
| --- | --- | --- | --- | --- | --- |
| 2025-05-01 to 2025-05-30 | 35 | 35 | 13,584 | 388.11 | 374 |
| 2025-05-31 to 2025-06-29 | 124 | 124 | 30,862 | 248.89 | 115 |

## Content intelligence

brand_performance.csv. Categories use supplied labels, keyword classifications, and manual edits where available. Lower-volume categories worth testing: Gaming.

| Category | Rows | Engagement rows | Median engagement | Median reach | Test opportunity |
| --- | --- | --- | --- | --- | --- |
| Offers and promotions | 65 | 65 | 110 | 2,794 | False |
| Product launches | 31 | 31 | 209 | 5,331 | False |
| Lifestyle | 29 | 29 | 139 | 3,310 | False |
| Educational content | 27 | 27 | 129 | 3,315 | False |
| Gaming | 23 | 23 | 313 | 6,250 | True |
| Camera features | 19 | 19 | 147 | 3,501 | False |

## Competitor intelligence

Example comparison from 1 source pair(s). brand_performance.csv and competitor_performance.csv share the platforms shown. Posting volumes use each source's observed coverage. Any engagement medians use dates shared by the accounts on that platform.

Counts by account and shared platform

| Platform | Account | Rows | Dated rows per week | Median interactions |
| --- | --- | --- | --- | --- |
| Facebook | Aster Mobile | 34 | 2.67 | 218 |
| Facebook | Kite Devices | 21 | 1.77 | 256 |
| Facebook | Orbit Handsets | 30 | 2.69 | 213 |
| Instagram | Aster Mobile | 104 | 8.09 | 145 |
| Instagram | Kite Devices | 21 | 1.69 | 142 |
| Instagram | Orbit Handsets | 32 | 2.6 | 212 |
| YouTube | Aster Mobile | 56 | 4.4 | 178.5 |
| YouTube | Kite Devices | 18 | 1.77 | 220.5 |
| YouTube | Orbit Handsets | 43 | 3.34 | 257 |

Most published formats in this comparison

| Platform | Account | Value | Rows |
| --- | --- | --- | --- |
| Instagram | Aster Mobile | Reel | 32 |
| Instagram | Aster Mobile | Video | 30 |
| Instagram | Aster Mobile | Image | 22 |
| YouTube | Orbit Handsets | Reel | 22 |
| YouTube | Aster Mobile | Image | 20 |
| Instagram | Orbit Handsets | Reel | 20 |
| Instagram | Aster Mobile | Carousel | 20 |
| YouTube | Aster Mobile | Reel | 18 |

## Audience intelligence

130 comments in audience_comments.csv. Keyword themes can overlap and sentiment cues require manual review.

Conversation-to-action

| Theme | Comments | Suggested action |
| --- | --- | --- |
| Software updates | 69 | Publish an update-status FAQ with device-specific timelines. |
| Availability and pricing | 40 | Pin availability and pricing links by region. |
| Battery and charging | 37 | Collect device and usage details in a pinned support thread. |
| Gaming and heat | 14 | Ask for game, settings and session length in a feedback form. |
| Camera experience | 13 | Share a camera guide and collect examples from affected devices. |
| Service and repairs | 2 | Publish an escalation route and track unresolved cases. |

## Recommended actions

Engagement rose while efficiency fell
Review the extra publishing slots and protect formats with higher observed yield. Improve yield from the publishing calendar.

Summer Offers trailed on median engagement
Review the contents and publishing mix of Summer Offers. Improve median engagement with a comparable publishing mix.

Median engagement declined across the comparison windows
Review the declining segments and prioritize one for a matched retest. Recover typical post performance within a consistent segment.

Unusual engagement observations warrant review
Check flagged records against the source platform and publishing log. Separate genuine performance shifts from export anomalies.

## Suggested experiments

Keep cadence stable and replace a matched set of weaker posts with a higher-yield format.
Track Engagement per measured post plus total engagement. Evaluation window: Two comparable publishing weeks. Account for format, platform, paid support, and campaign mix when evaluating the result.

Hold platform and placement constant while comparing Play Beyond with Summer Offers.
Track Median engagement per measured post. Evaluation window: Two comparable publishing weeks. Account for format, platform, paid support, and campaign mix when evaluating the result.

Repeat an earlier strong creative template within the same segment and platform.
Track Median engagement per post vs. the prior comparable window. Evaluation window: Two comparable publishing weeks. Account for format, platform, paid support, and campaign mix when evaluating the result.

Compare the same post IDs in a fresh export and tag documented distribution changes.
Track Verified engagement per flagged post. Evaluation window: Next source-data refresh. Account for format, platform, paid support, and campaign mix when evaluating the result.

## Data limitations

brand_performance.csv: Missing values. category (53) Fill available fields at the source. Missing values are excluded from the respective calculation.

brand_performance.csv: Unusually large observations. A interactions value exceeds 20 times its median. Verify the source row before attributing the spike to content performance.

brand_performance.csv: Unusually large observations. A reach value exceeds 20 times its median. Verify the source row before attributing the spike to content performance.

brand_performance.csv: Unusually large observations. A impressions value exceeds 20 times its median. Verify the source row before attributing the spike to content performance.

Export boundaries and platform mix can affect results. Full export coverage is unverified.

Cross-group differences may reflect audience size, paid support, platform, or timing.

Changes in the set of published posts, paid distribution, and export coverage can affect the comparison.

The IQR baseline pools measured rows in the dataset. Subgroups may have different distributions.

## Methodology

Calculations ran in Python. Each source was processed separately. Exact duplicates and conflicting scoped post IDs were excluded. Blank metrics were excluded from calculations. Date-based rules use adjacent 30-day windows within the observed coverage. Times are UTC. Findings are descriptive and confidence labels are heuristic. 24 source-operation checks ran and 0 were unavailable. Objective planning: Local plan.
