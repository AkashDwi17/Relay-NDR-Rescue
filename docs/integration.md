# Integration and verification

The [sandbox](https://d2fx6o52qv8n2b.cloudfront.net) issues a key via POST /v1/sandbox/tenants. The client uses bearer authorization, GET /v1/ndr with status=open and pages of 50 until next_page is null, or an awb filter for direct lookup. Serviceability comes from GET /v1/pincodes/{pin}. Shipment POST suffixes are reattempt, address, payment-mode, rto and opt-out. Address updates retain the existing city. Cross-city changes require manual review.

Enable ENABLE_EVAL=true at process start. No staff login is needed for these two requests.

~~~http
POST /api/eval/conversations
Content-Type: application/json

{"awb":"YOUR_AWB","tms_api_key":"YOUR_TENANT_KEY"}
~~~

The response contains conversation_id and messages, an array of objects with text. Use the same identifier for each subsequent turn.

~~~http
POST /api/eval/conversations/{id}/messages
Content-Type: application/json

{"text":"Kal subah delivery kar do"}
~~~

The response contains messages after synchronous processing. External grading tenants stay out of desk metrics. Review the timeline with GET /v1/shipments/{awb} using the same bearer key.

One shared sliding window limits each key to 30 attempts per minute per process. Five attempts include exponential backoff, jitter and numeric Retry-After handling. The encrypted SQLite case records the proposed operation before transmission. Retries derive the same Idempotency-Key from tenant, event and canonical outcome. Ambiguous responses enter Review. An interrupted Syncing case also needs reconciliation by an administrator. Check the remote timeline before retrying. A single process lock serializes changes, so a slow sandbox can delay other chats. This is a pilot throughput limit.

## Checks

- Official sandbox read-back verified reattempt, address, opt-out, RTO and PREPAID_PENDING across English, Hinglish, Hindi and Tamil. Two confirmations produced one scheduled retry. Payment settlement is outside the app.
- Local smoke tests simulate a committed write with a lost acknowledgement and reopen smoke.db using smoke.key. The remote outage was not deliberately induced.
- 37 unit tests cover roles, replay isolation, confirmation, safety and transport behavior. 300 of 300 public sample outcomes matched offline on the fixed 2026-12-21 anchor. The sample harness disables Gemini. It does not grade free-form language quality.
- Chromium exercised all three logins and the simulated confirmation flow. Verify on the target Windows machine and hosted URL before submission.
