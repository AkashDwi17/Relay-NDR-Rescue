# Relay architecture

## How a shipment moves through Relay

```mermaid
flowchart TD
  T["Dellivery sandbox"] -->|"Open NDR pages"| I["Polling or lookup by AWB"]
  E["Automated evaluator"] -->|"Tenant key and AWB"| I
  I --> A["FastAPI conversation orchestrator"]
  C["Customer web chat"] <-->|"Private conversation ID"| A
  E <-->|"Customer messages and replies"| A
  A <-->|"Allowlisted terms and intent label"| G["Optional Gemini fallback"]
  A -->|"No reply after reminder"| V["Optional consented Twilio call"]
  A <-->|"Case, suppression, receipts"| D[("PostgreSQL or local SQLite")]
  A -->|"Confirmed change or STOP"| W["Rate-limited TMS client"]
  W -->|"Stable idempotency key"| T
  W -->|"Acceptance or uncertain result"| A
  O["Staff Operations and Admin"] <-->|"Timeline and takeover"| A
  O --> S["Role and session checks"]
  J["Staff Judge"] --> S
  S --> U[("SQLite account database")]
  J --> R["Isolated replay with simulated writes"]
  P["One-click evaluator access"] --> B["Browser workspace"]
  B -->|"Judge"| R
  B -->|"Read-only Admin summary"| D
  B -->|"Operations on assigned cases"| A
  W -->|"Evaluator Operations writes"| X["Separate reviewer sandbox"]
```

The desk polls the API for updates. FastAPI polls open NDRs in pages of 50 and waits three minutes between sweeps. The evaluation hook can start a conversation directly with a different tenant key. The chat URL contains a random capability in its fragment. Anyone with that link can act as the customer. Share it privately.

## Storage

| Table | Key and fields | Purpose |
|---|---|---|
| cases | id primary key, unique event digest, contact digest, indexed lookup, encrypted content | One row per tenant and NDR. Lookup uses tenant and AWB. The encrypted JSON includes TMS credentials, messages, timeline, language, draft, pending confirmation, write and disposition. |
| blocked | contact digest primary key | Suppress messages for a tenant and phone, falling back to AWB if the number is absent. |
| receipts | operation digest primary key, encrypted payload | Record accepted writes using the same operation identifier as the TMS. |
| accounts | email primary key, password hash, role | Admin, Operations or Judge. Passwords use Argon2. |
| sessions | token fingerprint primary key, email, expiry | Multiple sessions per account. Sign-out revokes a session. |

The first three tables use DATABASE_URL or local SQLite DB. PostgreSQL also stores a Fernet key check in relay_meta. The other two tables use AUTH_DB. On startup Relay rebuilds its queue from encrypted cases. The open feed inserts unseen events in batches and never deletes missing cases. Back up persistent SQLite volumes and separately protect DATA_KEY. Fernet encrypts case and receipt payloads. Digests and account metadata remain visible to a database reader.

## Decision and write path

1. Deduplicate by tenant and NDR. Apply suppression before sending an opening. A silent case receives one reminder after REMINDER_SECONDS and is assigned to a human after another interval.
2. Check STOP before other intents. Human takeover clears outstanding proposals. Language patterns, local character trigram matching and optional Gemini classification inform the policy. A model label cannot authorize a write.
3. Verify the PIN with the TMS or validate the slot in IST. Display the proposal and require a fresh confirmation. STOP records local suppression immediately and requests remote opt-out.
4. Persist Syncing, then POST with a key derived from event and sorted action payload. Retry transient failures with the same key. The client limits each tenant to 30 attempts per minute within one process. Record a receipt on acceptance. Uncertain writes enter Review. An admin checks the shipment timeline before retrying.
5. Count a scheduled delivery as an accepted action. Count a rescue only after a desk-verified delivery. Separate external evaluation tenants from the operational cohort.

## Trade-offs

- A single worker, one database connection and a process lock simplify concurrent confirmations. Slow API calls can block other chats. For multiple replicas move the limiter, durable work queue and transactional state to shared infrastructure.
- Polling avoids webhook provisioning. Open pages can shift during a sweep. Deduplication and later sweeps reconcile events still open. Monitor outreach lag.
- Fixed reply templates constrain commitments. Keyword filtering reduces PII exposure and loses context. Route uncertain changes to people. Avoid proxy access logs and body capture.
- The pilot measures chat creation and desk verification. Production needs channel delivery receipts, expiring links, retention controls, staff tenant boundaries and courier disposition reconciliation.

## Voice escalation

The five-second scheduler transitions unanswered conversations to Human after one reminder and another interval. On that transition a desk-only eligibility check compares the selected AWB and tenant, consent and destination. Customer mode additionally matches a digest of the normalized customer number. Judge and external evaluation sessions cannot initiate a phone call. Under the conversation lock the worker reloads the case and checks suppression before persisting a reservation. Only then does it issue one Twilio POST with a generic script. This favors missing a call over duplicating one after an ambiguous failure. A crash after reservation requires manual review. The status indicates API acceptance, not whether the person picked up. This pilot supports a single explicitly authorized destination and shipment at a time. A wider rollout needs a consent registry, calling hours, signed status callbacks and cross-case frequency caps.


## Optional fictional preview

The deployed one-click evaluator path uses REVIEW_TMS_KEY and works with PUBLIC_DEMO=false. When PUBLIC_DEMO=true, /api/preview provides fictional shipments for the role links. The browser role selects a view only. The server issues a separate random HttpOnly cookie scoped to /api/preview. The cookie grants no staff role. The operations and admin examples share one browser workspace, while Judge replays fictional inputs independently. Each workspace holds eight synthetic cases in process memory, expires after 30 minutes without requests and can be evicted at the 100-workspace limit. Reset, restart or eviction can discard examples. Use one worker.

The preview uses local language rules, simulated PIN checks and simulated outcomes. The staff desk and evaluation hooks retain the existing database and TMS integration. Never enter real addresses in the walkthrough. Disable PUBLIC_DEMO outside the review period if public access is unnecessary.

## One-click evaluator roles

REVIEW_TMS_KEY must belong to an independent official sandbox. The public role links are navigation within an isolated workspace. They grant no staff sessions. Admin exposes only a read-only workspace summary and configured brand rules. Switching to Operations allows takeover and confirmed writes on the same assigned shipments. Judge runs local scenario replay.

The API issues a two-hour HttpOnly cookie scoped to /api/review. Its authenticated random value and the tenant key identify a workspace. The browser receives aliases instead of internal customer chat IDs. Every Operations lookup checks membership on the server. Encrypted cases persist in the existing case database with source evaluation, excluded from staff metrics. The timer can send one reminder. Reviewer cases disable voice and external model classification. The TMS client, confirmation logic and receipts are shared with the main application.

A single process assigns up to 20 unused events initially, then 15 per request up to 50, with twelve allocations per minute. The allocator samples spaced pages of the pilot and prioritizes less common reasons. Delivered and Returned are one-time workspace annotations after confirmed recovery and never change the courier record. The tenant is finite. Expiry removes access and does not recycle cases. When depleted, provision a separate fresh reviewer tenant and update only REVIEW_TMS_KEY. The Judge lab remains usable if the feed is empty. Protect the host with rate limits before wider public use.
