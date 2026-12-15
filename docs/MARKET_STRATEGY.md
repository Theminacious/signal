# Market strategy intelligence

V2.2 derives strategy views from the normalized Instagram snapshot SIGNAL already collected. The private Streamlit session caches frames and intelligence by collection run ID. Changing sections, asking a question, and preparing a PDF require no new Meta requests.

## Evidence and confidence

Each finding records its ID, media IDs, source links, selected period, observed publication range, sample size, measured count, calculation method and coverage. At least eight supporting posts with provider feed exhaustion can qualify for stronger sample evidence. At least three supporting posts without known incomplete coverage qualify for moderate sample evidence. Other matches are limited. A reached date boundary does not guarantee that every unseen post is older.

Product extraction uses brand-aware model patterns in captions and hashtags. It normalizes spacing, capitalization and explicit aliases such as Pro Plus and Pro+. Model variants and explicit 5G suffixes remain distinct. Feature mentions describe caption language. They do not verify specifications or launch dates.

Campaign candidates use same-brand posts published within 14 days of a supporting post. Explicit names outrank inferred evidence. Inferred candidates use specific shared tags, a shared model with specific tags or lexical similarity, or at least five shared caption words with 30% token overlap. Generic account and brand tags are filtered. Groups can overlap or stitch adjacent clusters. Lexical matching can miss paraphrases. Generic recurring themes are separate. Campaign totals and medians count only posts with both likes and comments. Follower rates use the current follower count.

Content gaps compare each competitor with the primary brand over overlapping observed dates. Each side needs eight captioned posts, the competitor needs three examples, and the frequency gap must be at least 20 percentage points. Experiments specify creative, control and a 72-hour comparison. A rising sample theme requires at least two brands each increasing by 20 points over two equal slices, with at least five captioned posts per slice and three recent matches. Neither finding establishes causation or business impact.

## AI and history

Ask SIGNAL uses deterministic routing and calculations first. Optional Gemini receives only the submitted question and returns one allowlisted intent. The feature is opt-in. Retrieved captions, evidence records, URLs, stored history and credentials stay local. Captions are untrusted data for local matching and display.

Content Ideas creates local draft concepts based on manually selected audience, tone and objective. A source pattern can inspire an idea without making it a verified finding. History compares actual manual snapshots and distinguishes newly published posts from older items first observed by SIGNAL. Sample windows and coverage can differ.

The private mode remains local. External production requires applicable Meta approval, authentication, tenant isolation, durable limits and retention governance. The public workspace remains synthetic.
