# Security and privacy

Local Live Mode is intended for one trusted operator on a loopback server. The public entry point clears live credentials from the process environment and disables the feature. The private runtime reads credentials server-side. It sends the User token as a header to the fixed HTTPS Graph host, blocks redirects, validates field-expression components and returns sanitized provider errors. It never fetches profile URLs or media assets.

Captions are displayed as table text. Evidence links are validated Instagram post links. Gemini receives the submitted question for routing when explicitly enabled. It receives no retrieved captions, profile rows, provider error bodies, or tokens. Export payloads use the existing session-bound mechanism.

History is opt-in and local to the operator. Runs are written atomically to `private_data/instagram.sqlite3`, which is ignored by Git. History retains up to 100 saved runs. Deletion is exposed under History and uses SQLite secure deletion. Backups are governed by the operator's local backup policy. History is shared by anyone who can access the same private server and is unsuitable for multi-tenant use. Current in-memory runs are session-bound.

The adapter collects public profile metrics and post metadata without follower identities, individual commenter records, media downloads, or third-party scraping.
