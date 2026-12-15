# Live measurement definitions

- Public interactions are likes plus comments on the same post. A post enters the interaction denominator only when both counts exist.
- Per-post follower rate is public interactions divided by the account's current follower count, times 100. A missing or zero denominator makes the rate unavailable. Averages and medians use eligible per-post rates. The ratio of sums equals the mean rate for this workflow because each post uses the same account-level follower snapshot.
- Likes and comments totals report their own eligible counts. Empty metric sets remain unavailable. Raw zero remains zero.
- Format shares use rows with a known format. The table reports the number of posts with known formats.
- Observed-span frequency counts dated sample posts per week between the first and last observed UTC day. It describes the sample and can overstate or understate publication cadence for a bounded window.
- Date-range selection applies the same UTC interval to every profile. First and last observed dates, pagination status, and post age help expose differences in coverage. Latest-post samples can have different dates and post ages. Charts show descriptive values and do not adjust interactions for exposure time.
- Meta documents Reel `view_count` where returned. The historical Explorer samples contained no views. Captured views remain nullable. Public engagements may reflect paid promotion. Private reach, impressions, saves, shares and audience demographics are unavailable.
- Campaign candidates group repeated hashtags for a brand when consecutive posts are no more than 14 days apart. Keyword matches are caption evidence. A theme occurrence provides no standalone evidence of a market trend.

- Concentration is the leading post’s share of a brand’s measured interactions. The briefing calls it out at 40% or higher. The high-outlier rule uses the upper outer fence at Q3 + 3 × IQR, requires at least five measured posts, and requires a positive IQR.
- The briefing compares brands within fixed post-age bands when at least two brands have at least five eligible posts each. It describes observed medians within that band. Public metrics are snapshots and do not give historical engagement at an exact age.
- Feed exhaustion with dated posts is distinguished from observing an older date after descending timestamps. A post or page cap, repeated page, or provider error leaves date coverage incomplete. Observe and report the requested window separately from the sampled dates.
