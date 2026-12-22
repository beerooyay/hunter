# Mech Command Center (staged prototype)

The search writes its normal CSV files. A separate nice-19/idle-I/O process tails only new complete rows, sends bounded snapshots every 60 seconds, and exits without changing the hunt result if telemetry fails. There are no HTTP requests in the engine. The existing artifact collector remains authoritative and independent. A 15-second dashboard polling interval is independent of each runner's 60-second publishing cadence.

- `mech_snapshots`: idempotent per run/attempt/shard/sequence, cumulative counters, highest observed merit and available modeled tail mass.
- `mech_candidates`: live candidates from frozen-record improvements or merit >= 29 (not independently verified yet).
- `mech_verified`: independent GMP checks; no primality certificates implied.
- `mech_dashboard_members`: allowlisted authenticated account IDs, private by default. No anonymous reads.

## Setup (not live until completed)

1. Provision a dedicated Supabase project, apply schema.sql, enable a private member account in Auth, and insert its UUID into mech_dashboard_members. Never put a service-role key in the frontend.
2. Deploy ingest.ts as edge function `mech-ingest` with platform JWT verification disabled only because this handler verifies GitHub Actions OIDC issuer, signature, audience, repository ID, exact ref, exact workflow and run claim via JWKS itself.
3. Set GitHub repository variable MECH_TELEMETRY_URL to the function's HTTPS endpoint. No write credentials are stored in GitHub; the Actions job requests a short-lived audience-bound token.
4. Serve index.html with a static HTTPS host. Sign in with the Supabase project URL, publishable key, and allowlisted account.
5. The dormant workflow is intentionally push-triggered only when command-center/launch.marker changes with the exact launch commit message. Reservation 90001 is explicitly separate from prior standard wave numbers; only launch after checking range allocation, cloud capacity and existing queued work. A workflow rerun is gated off. Do not modify the current campaign.

Tested local incremental CSV parsing (including incomplete writes), exact decimal multiplier preservation, and the dashboard JS parser. No live database, browser login or actual runner overhead has been verified yet. Final artifacts remain the fallback for missing telemetry.
