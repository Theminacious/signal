# SIGNAL V2 | Instagram live data feasibility

Reviewed 14 December 2026.

**Decision.** Use Meta Business Discovery with Facebook Login for the first live test. It is the shortest verified authorized path once a Facebook user with an eligible linked account and a scoped token is available. Meta advertises Business Discovery for Unified Login as well. The Facebook Login flow has a documented Graph API Explorer setup for local testing. [Business Discovery guide](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-discovery) · [Facebook Login quickstart](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/get-started)

**Initial proof-of-concept verification status.** The Samsung Mobile smoke command reached credential validation. This workspace had no Meta access token or calling Instagram user ID, so it made zero provider requests and incurred zero provider charges. There are no live returned fields, observed missing-field counts, or live execution times to report. The automated tests use controlled provider responses. Target eligibility, field availability, and pagination syntax against a real response remain open until the credentialed run.

The stakeholder subsequently verified public profiles in Graph API Explorer with v27.0. Sampled media omitted view counts. Private acceptance results are retained outside this repository.

## Repository and integration boundary

`app.py` runs the Streamlit workspace. `streamlit_app.py` starts its synthetic-only public demo. `core/importer.py` reads CSV and XLSX and records source rows. `core/schema.py` prepares `Source` and `Dataset` records with normalized dates, counts, mappings, and quality issues. `core/scope.py`, `core/planner.py`, and `core/workspace.py` resolve the reviewed scope and orchestrate deterministic investigations. `core/metrics.py`, `core/investigator.py`, `core/content.py`, and `core/intelligence.py` apply coverage rules and compute performance, competitor, and audience findings. `core/exports.py` and `reports/generator.py` use this evidence for downloads and reports.

The collector runs with `python -m live_data` and produces JSON. It uses a provider protocol and typed result records. It has no imports from the Streamlit, upload, analytics, reporting, or public demo paths and adds no dependencies.

## Official API and field coverage

The request uses `GET https://graph.facebook.com/v27.0/<CALLER_IG_ID>` with `business_discovery.username(<target>)` field expansion. The caller is a linked professional account with authorized Page access. Targets are eligible public Business or Creator accounts. Consumer and age-gated accounts are outside the API coverage. Meta documents cursor pagination on the nested media edge. Direct media reads on competitor IDs require permissions Business Discovery does not grant. [Business Discovery endpoint reference](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery) · [Facebook Login API limitations](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login) · [Graph API versioning](https://developers.facebook.com/docs/graph-api/guides/versioning)

| Output | Source and limitations |
| --- | --- |
| Username, profile URL | Provider username checked against the input. The URL is canonicalized from that handle. |
| Followers | `followers_count` is the current profile count. |
| Post ID, permalink | Media `id` and `permalink`. Repeated IDs retain the first observed record. |
| Caption, hashtags | `caption` as supplied by Meta. Extracts hashtags from available captions. A missing caption gives null hashtags and a caption with no hashtags gives an empty list. |
| Publishing timestamp, format | `timestamp`, `media_type`, `media_product_type`. Reel labeling uses Meta’s product type. |
| Likes, comments | `like_count` and `comments_count`. Owners can hide likes. Counts retain the provider's scope. |
| Views | `view_count` is documented for Reels in Business Discovery. It can include paid and organic views, and eligible Facebook crosspost views. General video views are only captured if Meta returns the field. |
| Collection timestamp and source | UTC observation time for the profile and each post, with provider and API version at snapshot level. |

Absent or invalid counts remain null. A reported zero remains zero. Competitor reach, impressions, saves, shares, and audience insights have no collection path in this proof of concept. [Instagram media reference](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media)

Meta explicitly assigns Business Discovery to **Platform Rate Limits**. The documented app-token formula is 200 calls per rolling hour times the number of active users. Meta does not publish the Facebook user-token quota. The general Instagram Platform impressions-based quota is a separate rule. Monitor `X-App-Usage` and App Dashboard when running at larger volume. This collector stops on HTTP 429 and known Graph throttling codes, reports the wait from `Retry-After` when supplied, and applies a 60-second default otherwise. It does not automatically retry. [Meta Graph API rate limits](https://developers.facebook.com/docs/graph-api/overview/rate-limiting/)

## Provider alternatives and cost

| Provider | Coverage and advertised pricing | Suitability |
| --- | --- | --- |
| Meta Business Discovery | Profile and media fields on eligible professional accounts. No per-result charge is listed for this Graph read. Estimated direct provider cost is **$0** for a run. | Official API and selected path. Access and quotas depend on the calling app and user. |
| Apify `apify/instagram-scraper` | Profile details, posts, and Reels via URL. Advertises $5 in free-plan credit and $2.70 per 1,000 results on that tier. Starter, Scale, and Business list $2.30, $1.90, and $1.50 per 1,000 results with monthly plans. One profile plus 30 posts would be about $0.084 at the free-plan event rate if exactly 31 billable results are emitted. | Verify Actor-specific result schemas and whether profile and media require separate runs. The Actor Run API exposes `maxTotalChargeUsd` for pay-per-event and `maxItems` for pay-per-result. Confirm the Actor billing model in the console before using either cap. |
| Bright Data Instagram Scraper API | Separate profile, post, and Reel data products. Advertises 5,000 free monthly records and pay-as-you-go at $1.50 per 1,000 successful records. Offers monthly spend limits. | The product advertises unblocking and CAPTCHA solving. Those collection methods are out of scope. |

Vendor prices are advertised terms, and example costs are estimates. Vendor access and public visibility do not establish Meta authorization. No evidence was found in the reviewed product materials that either scraping product has Meta's permission for this use. A vendor route would require documented Meta-authorized collection and terms permitting delivery and competitive analysis for this use case. [Apify input](https://apify.com/apify/instagram-scraper/input-schema) · [Apify pricing](https://apify.com/apify/instagram-scraper/pricing) · [Apify Actor Run API](https://docs.apify.com/api/v2/actors-runs-post) · [Bright Data pricing and product](https://brightdata.com/products/web-scraper/Instagram) · [Meta on authorized and unauthorized scraping](https://about.fb.com/news/2021/04/how-we-combat-scraping/)

## Obtain credentials for a local live check

1. Use an Instagram Business or Creator account you control. Connect it to a Facebook Page. Use a Facebook user with task access to that Page and a role on your Meta developer app for development-mode testing.
2. In [Meta App Dashboard](https://developers.facebook.com/apps/), create or select the app and configure Instagram API with Facebook Login and Facebook Login for Business as documented. In [Graph API Explorer](https://developers.facebook.com/tools/explorer/), select that app, choose **User Token**, and grant `instagram_basic`, `instagram_manage_insights`, and `pages_read_engagement`. Add `pages_show_list` for the Page lookup. If the Page role was granted through Business Manager, the Business Discovery reference also requires either `ads_read` or `ads_management`. The collector only calls Business Discovery even though the endpoint requires the insights permission.
3. In Explorer with the Facebook **User** access token, call `GET /me/accounts` to find the linked Facebook Page ID. Then call `GET /<PAGE_ID>?fields=instagram_business_account`. Use the returned `instagram_business_account.id` for `SIGNAL_META_IG_USER_ID`. Use the original Facebook User token for `SIGNAL_META_ACCESS_TOKEN`. The Page ID, Page token, and competitor ID are different values.
4. Export the values in your local shell or inject them through your environment. The standalone module reads process environment variables. If your app requires App Secret Proof, set `SIGNAL_META_APP_SECRET` locally as well. The adapter sends the derived proof, and keeps the token in the Authorization header. [Facebook Login quickstart](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/get-started) · [Business Discovery permission reference](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery) · [Secure Graph API requests](https://developers.facebook.com/docs/graph-api/guides/secure-requests/)

For external app users, request Advanced Access where required for the relevant permissions in App Review. Complete business verification and the data-handling questions as applicable. Meta expects working reviewer access, a recording showing each requested permission in use, at least one successful permission test call within 30 days of submission, and app details such as an icon. Supply the privacy policy and deletion details required by the dashboard, and demonstrate the use of Business Discovery for the review. Break out the production review from local development-mode testing. [App Review submission walkthrough](https://developers.facebook.com/documentation/resp-plat-initiatives/individual-processes/app-review/submission-guide) · [Data handling questions and business verification](https://developers.facebook.com/docs/resp-plat-initiatives/individual-processes/data-handling-questions/faqs/)

## Run and verify

```bash
python -m live_data https://www.instagram.com/samsungmobile/
```

If the first handle is ineligible, try `https://www.instagram.com/oneplus/` with the permitted credentials. A successful run should return the requested profile and real post rows. The JSON includes all normalized fields, per-field null counts, source, elapsed seconds, request count, pagination status, estimated provider cost, and measurement limitations. Verify that at least one post has an actual stable media ID and Instagram permalink. Record which fields are missing and whether cursor pagination yields distinct IDs. Only a credentialed successful response with actual profile and post data closes Phase 1 acceptance.

A CLI invocation can issue up to three requests for ten records each, with an eight-second socket timeout and a 512 KiB response cap per request. API requests go only to the fixed HTTPS Meta Graph host. The adapter rejects redirects and uses validated usernames, IDs, versions and cursors. A reused collector instance has a five-minute in-memory success cache and a lifetime limit of 12 outbound attempts. Cache, rate-limit cooldown, and request accounting are process-local. Separate CLI invocations start fresh, so honor the reported retry interval across invocations. There are no paid collection endpoints in the collector.
