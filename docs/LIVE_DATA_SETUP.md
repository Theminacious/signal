# Run the private Instagram workspace

Use the existing Python environment, or install `requirements.txt` into a virtual environment. Configure an ignored `.env` at the repository root, or inject the same variables into the server process.

```dotenv
SIGNAL_PRIVATE_LIVE=1
SIGNAL_META_ACCESS_TOKEN=
SIGNAL_META_IG_USER_ID=
SIGNAL_META_API_VERSION=v27.0
SIGNAL_META_APP_SECRET=
```

Set the token and connected professional account ID locally with a secure editor or secret manager. Set the App Secret only if requiring App Secret Proof. Process environment values take precedence over `.env`.

Use Facebook Login with `instagram_basic`, `pages_read_engagement` and `instagram_manage_insights` for Business Discovery. Use `pages_show_list` for finding the connected Page during setup. The runtime calls the Instagram account node and does not invoke Business Management API. Its documented Business Discovery permissions do not include `business_management`. A Page role granted through Business Manager can separately require `ads_read` or `ads_management`. [Endpoint requirements](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery)

```bash
.venv/bin/python -m live_data --check
.venv/bin/python -m live_data https://www.instagram.com/infinixindia/
.venv/bin/python -m streamlit run app.py --server.address 127.0.0.1
```

Open the local Streamlit URL and choose **Live Market Intelligence**. The credential check verifies access to the calling account. The subsequent profile command verifies Business Discovery access.

Explorer User tokens expire and may be invalidated or lose grants. Check the actual expiry, app, and scopes in the [Access Token Debugger](https://developers.facebook.com/tools/debug/accesstoken/). On Graph code 190, obtain a fresh scoped User token using Explorer or Facebook Login for Business, replace the local secret, and rerun the check and profile lookup. For longer-lived User tokens follow Meta's server-side exchange procedure and confirm the returned expiry before relying on it. Reauthenticate when required. [Facebook Login access tokens](https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived/)
