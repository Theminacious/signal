# Deployment readiness

The hosted target is now the [V2.4 single public Community Cloud application](V24_COMMUNITY_CLOUD.md). The local pilot guidance below applies to workstation development and private test runs.

Use the private loopback app for local verification. The existing hosted entry point remains synthetic. No deployment or Meta app publication was performed.

External use requires completed live acceptance, an authenticated private deployment, authorization per organization, tenant-specific credentials and storage, encrypted secret management, and durable provider request and cooldown budgets. Verify approved uses under the Meta Platform Terms and confirm the appropriate Advanced Access and App Review status for each runtime permission. Confirm Business Verification and any independent Tech Provider Access Verification requirements if other businesses will grant the app permissions. App roles used in Explorer are development access. Review data handling, retention, deletion, token renewal and revocation before onboarding external users. [App Review](https://developers.facebook.com/docs/app-review/) · [Tech Provider requirements](https://developers.facebook.com/docs/development/release/tech-providers/)

See the [V2.3 private pilot architecture and approval checklist](PRIVATE_PILOT.md) for the gated single-owner implementation and external readiness steps.
