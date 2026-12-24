# Relay v4 · Dellivery NDR Rescue

[हिंदी में Windows setup, credentials और voice testing](docs/SETUP-HINDI.md) · [Architecture](ARCHITECTURE.md) · [Discovery](docs/discovery.md)

A FastAPI service polls the Dellivery v1.1 sandbox, opens a multilingual web conversation, verifies customer changes and writes them back to the TMS. React provides the chat, recovery queue, administration overview and isolated Judge lab. Python 3.12 is recommended. The built UI is included.

## Evaluators — start here

[Open Relay](https://relay-ndr-rescue.onrender.com/) and choose **Continue as Operations**. Evaluator access needs no email or password. Use fictional details only.

| Access | Quick check |
|---|---|
| [Operations](https://relay-ndr-rescue.onrender.com/?review=operations) | Open Customer chat, request a delivery slot, check the date and confirm. Inspect the timeline. Try takeover and resume on another shipment. Confirmations update a dedicated official sandbox. |
| [Admin](https://relay-ndr-rescue.onrender.com/?review=admin) | In the same browser, check the updated resolution count and brand policies. This view is read-only and scoped to your assigned cases. |
| [Judge](https://relay-ndr-rescue.onrender.com/?review=judge) | Try Hindi, Tamil, English or Hinglish and inspect the simulated decision. This scenario lab never writes to the TMS. |

The automated evaluator uses its own sandbox key and the two exact POST endpoints below. Staff sign-in remains separate. Evaluator workspaces expire after two hours. Keep cookies enabled and open Customer chat in the same browser.

### Quick test in one browser

1. Open Operations and pick a waiting **Unreachable** shipment. Open **Customer chat** and request a valid slot, for example “कल सुबह” if tomorrow is an eligible delivery day.
2. Check the proposed date and slot before replying “हाँ”. Look for the accepted reattempt in Activity. A confirmed reattempt can increase Resolved while Rescue rate stays unchanged.
3. In this evaluator workspace, record **Delivered** or **Returned** to test final reporting. This is a one-time sandbox annotation. Open Admin in the same browser to see the updated numbers.
4. Open Judge for repeatable scenarios such as STOP or an invalid PIN. No staff login is required.

### Enable evaluator access

Run `python setup_review.py` once on the operator's machine. It creates and checks a separate sandbox, or reuses the local review.key. On Windows run `(Get-Content -Raw .\review.key).Trim() | Set-Clipboard` and privately paste into REVIEW_TMS_KEY in Render. Keep PUBLIC_DEMO=false. Never commit keys or replace TMS_API_KEY. Use a different tenant for automated tests. After deployment run `python setup_review.py verify` to check anonymous access on the linked host. Each new browser gets up to 20 unused shipments. Choose Load more shipments for another 15 at a time, up to 50. On a resolved recovery, use Delivered or Returned to record a final workspace result. This changes evaluator metrics only and sends no additional TMS request. The check allocates a workspace without confirming an action. Remove REVIEW_TMS_KEY to turn this feature off.

## Persistent case storage

1. Before redeploying, save any accessible database backup. The open feed cannot reconstruct lost conversations or opt-outs.
2. Use a dedicated PostgreSQL database. In the Render service environment, set DATABASE_URL to its complete TLS URL, REQUIRE_POSTGRES=true, DEMO=false, LOCAL_REHEARSAL=false, SEED_DEMO=false and PUBLIC_DEMO=false. Keep the original DATA_KEY, RELAY_ACCOUNTS_B64 and TMS_API_KEY. Store secrets outside Git.
3. Run one instance and one worker. Check /health for storage=postgresql, mode=remote and evaluation_enabled=true. Missing required storage or an incorrect encryption key prevents startup.
4. Verify a resolved sandbox AWB with the Resolved filter after restarting. Previously stored cases remain even when the feed returns only open shipments. Switching to an empty database starts a new history. No existing SQLite files are imported automatically.
5. Accounts and sessions still use AUTH_DB. On an ephemeral host restore accounts from RELAY_ACCOUNTS_B64 at boot. Users may need to sign in again.

## Staff test logins

The **Staff sign in** form is for provisioned accounts. Evaluators can use the three links above without any credentials. For a private installation, follow the [role and account guide](docs/LOGIN.md). Never publish a staff password, database URL or account export.

## Configuration and feature status

[.env.example](.env.example) contains blank secret fields and local mock defaults. Copy it to .env only for a new installation. The official launcher overrides local mock settings. RELAY_PORT selects the local port and defaults to 8000. Use the Docker settings below for hosted grading. See [ARCHITECTURE.md](ARCHITECTURE.md) for the diagram, storage model and design trade-offs.

| Area | Implemented and checked | Remaining validation |
|---|---|---|
| M1 | [Discovery note](docs/discovery.md) and success targets | Confirm operational baselines in a rollout |
| M2, M4 | Official sandbox, paging, retries, rate limits, idempotency, encrypted case timeline | Re-run both hooks on the deployed host |
| M3 | Four language variants, slot, address, landmark, prepaid, RTO, one reminder | Hidden conversations and actual delivery outcomes |
| M5 | Desk filters, takeover, resolution metrics, role-specific views | Hosted incognito and restart checks |
| M6 | Allowlisted model input, restricted offers, opt-out, access controls | Check host logging and secret handling |
| G1, G2 | Offline evaluation, spend per verified rescue, brand policy file | Enter measured spend and configure each pilot brand |
| Bonus | Hindi and Tamil script, TMS PIN lookup, single outbound voice notification | Twilio adapter tested with mocked provider responses. A real call requires credentials and consent. |

## AI usage log

AI assistance also covered the evaluator walkthrough, dashboard definitions, the PostgreSQL storage adapter, evaluator access, deployment documentation and restart tests.

| Work | AI assistance | Validation and limits |
|---|---|---|
| Implementation | ChatGPT/Codex assisted with Python orchestration, TMS adapter, role-specific React UI and documentation. | Regression tests, browser role flows and sandbox reads after writes. Review generated changes before release. |
| Runtime | Optional Gemini classifies uncertain allowlisted keywords. Local language rules and trigram matching handle other turns. | The model cannot directly invoke the TMS. Responses use local templates and changes require confirmation except STOP. |
| Evaluation | AI assisted with conversation rules and test design, including duplicate confirmations, lost acknowledgements and role isolation. | 78 unit tests and 300/300 public sample outcomes offline. Gemini is disabled for scoring. No claim of hidden-test performance. |

## Reading the dashboard

| Metric | What it measures |
|---|---|
| Contacted | Cases with a conversation message, usually the agent’s opening prompt. This does not establish that a customer read or replied to it. |
| Resolved | Cases with an accepted update and a recorded resolution time. A confirmed return can also resolve a case. |
| Rescue rate | Cases marked delivered divided by all NDRs in the current workspace. A scheduled retry alone contributes zero deliveries. |
| Median resolution | Median time from case creation to resolution among resolved cases. |

The staff queue covers the main tenant. Evaluator views cover only assigned cases. Queue filters narrow the list while the metric cards summarize the workspace. Staff should mark a delivery or return only after courier verification. Evaluator results stay separate.

## Conversation checks

Try these in Judge with fictional details or on an unused evaluator shipment. Dates use India time, from today through three days ahead, excluding Sundays. If an example lands on Sunday, use another eligible day.

| Customer message | Expected behavior |
|---|---|
| Kal nahi parso aana | Keep the day after tomorrow and ask for a slot. |
| Tomorrow morning, sorry evening | Confirm the evening slot. An unresolved choice such as “morning or evening” requires clarification. |
| Cancel mat karna | Discard any pending cancellation. |
| I already received my order | Clear any pending slot and ask Operations to verify delivery. |
| I never ordered this | Ask the customer to check with their household. If they insist, ask for confirmation before requesting a return. |
| tomorow mornng | Recognize these common typos and request confirmation. |
| Tomorrow evening and pay online | Confirm the slot first. Reply PREPAID to submit both requests, SLOT for delivery only, or No to abandon both. A repeated Yes submits neither. |

Combined delivery and payment requests use two sequential TMS writes with separate idempotency keys. If the slot succeeds but payment is uncertain, check Activity and retry the payment from staff Admin. A successful first request is not rolled back. Other conflicting combinations may ask for one change at a time. STOP overrides pending choices. Judge simulates these actions.

## Dashboard checks

Use Customer chat to reply to a shipment. Desk messages are staff replies. A customer can select Hindi, Tamil, Hinglish, English or Auto. A pending slot survives a language change. The web chat checks the displayed message count before accepting a reply and always honors STOP. A scheduled retry counts as resolved only after TMS acceptance. Rescue rate counts verified deliveries across the NDR queue.

The Judge lab uses fictional local data. Follow the suggested messages to compare the scenario goal with the result and inspect the simulated JSON. A custom conversation is ungraded. No live voice, model or TMS call runs in this lab.

The single backend process keeps a summary of queue rows in memory after first read. PostgreSQL holds deployed cases. SQLite remains available locally. Keep the same DATA_KEY. A login snapshot only restores staff accounts. For a host without a shell, create local test accounts and run `python desk_auth.py export | Set-Clipboard` in PowerShell. Paste privately into the host secret RELAY_ACCOUNTS_B64. Never commit this value.

Check /health for remote mode, evaluation_enabled and feed_status. Then run `python official.py verify https://relay-ndr-rescue.onrender.com` only if this is your deployed app. It provisions an isolated sandbox tenant and performs a real sandbox reattempt with duplicate confirmation.

## Evaluator contract

Set ENABLE_EVAL=true before startup. Retain the exact routes and JSON field names. See [API examples](docs/integration.md).

| POST path | Request fields | Response fields |
|---|---|---|
| /api/eval/conversations | awb, tms_api_key | conversation_id, messages with text |
| /api/eval/conversations/{id}/messages | text | messages with text |

TMS write suffixes are reattempt, address, payment-mode, rto and opt-out. Internal action labels remain reattempt, address_update, prepaid, rto and opt_out. No separate evaluator tool-name list was supplied in the brief.

## Run on Windows

Existing v2 users should follow [the upgrade guide](docs/WINDOWS.md). For a clean checkout, open PowerShell at the project root.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe desk_auth.py create admin
.\.venv\Scripts\python.exe desk_auth.py create operations
.\.venv\Scripts\python.exe desk_auth.py create judge
.\.venv\Scripts\python.exe official.py
~~~

Open http://127.0.0.1:8000 and select your assigned role. The first launch provisions a private tenant unless a TMS_API_KEY is supplied. Keep sandbox.key, desk.key, accounts.db and official.db private. Back up the encryption key along with the database in separate secure storage. Stay with one worker. Allow a few minutes for the paginated feed. The app opens chat threads locally. Operations can copy a private customer chat link from a selected shipment. This pilot does not deliver outbound WhatsApp notifications.

In another terminal at the same folder, run the following checks. Verification creates a separate test tenant and schedules one sandbox retry. The offline evaluation uses a fixed Monday and a serviceability stub. The 300 sample outcomes do not establish accuracy on hidden conversations.

~~~powershell
.\.venv\Scripts\python.exe official.py verify
.\.venv\Scripts\python.exe pilot.py fetch
.\.venv\Scripts\python.exe run.py check
~~~

For local simulation only, stop the app and run python run.py pilot after fetching the pack. For UI changes use npm ci followed by npm run build. Edit brands.json to configure greetings, languages and allowed actions. Gemini is optional for uncertain intent. Use GEMINI_API_KEY and GEMINI_MODEL in a private .env file. Only allowlisted keywords are sent. Set PILOT_COST_INR to total cohort spend for estimated cost per desk-verified rescue.

## Hindi-first voice and language support

Customer language wins when provided. Missing preferences default to Hindi. The Judge lab starts in Hindi. Choose No reply · voice to fast-forward through one reminder and desk handoff. Play preview uses browser speech synthesis when available. This is a simulation. Enter STOP or स्टॉप in customer chat to opt out. Official address corrections call the serviceability API. The lab rejects 999999 as a fixture.

Voice is off by default. To test without telephony, set VOICE_MODE=simulate before the second no-reply interval. In test mode the provider dials only the operator-configured test phone for one selected sandbox AWB. In customer mode the number must also match the recorded phone. Both require explicit VOICE_CONSENT=true, VOICE_AWB, VOICE_TO and TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM. Do not call dataset numbers. Hindi and Hinglish use Hindi speech. Tamil and English use their corresponding voices. No audio is recorded by the application. A submitted call cannot be recalled by a later STOP. Review the [call setup](docs/SETUP-HINDI.md) and [Twilio voice rules](https://www.twilio.com/en-us/guidelines/in/voice) before live testing.

## Publish and deploy

Use the clean extracted source folder, separate from the installed working folder. Create a new **public** repo after brief unlock. With authenticated GitHub CLI run these commands after checking the staged file list. Exclude all secrets, database files, local datasets, installers from older versions and backups.

~~~powershell
git init -b main
git add .
git diff --cached --name-only
python preflight.py
~~~

Only proceed after checking staged changes and remediating any sensitive files.

~~~powershell
git commit -m "Implement Dellivery NDR rescue pilot"
gh repo create Relay-NDR-Rescue --public --source=. --remote=origin --push
~~~

1. Connect this repository to a Docker web host with HTTPS and the PostgreSQL settings above. Use the included Dockerfile, one instance, one worker, health path /health.
2. Set DEMO=false, SEED_DEMO=false, ENABLE_EVAL=true, LOCAL_REHEARSAL=false, TMS_BASE_URL=https://d2fx6o52qv8n2b.cloudfront.net. Store TMS_API_KEY privately using the contents of sandbox.key or a separate newly provisioned tenant. A fresh tenant avoids reusing previous demo shipments. Only for an empty new installation, generate a fresh DATA_KEY locally with the following command and store it as a persistent host secret. Never rotate it without a data migration. Set optional Gemini and cost variables as needed. Docker sets AUTH_DB, DB and COOKIE_SECURE. Do not run official.py as the Docker start command.
3. Deploy with the account snapshot above or use a persistent AUTH_DB. To provision new accounts in the host shell run python desk_auth.py create admin, then repeat for operations and judge with separate emails. Use the passwordless evaluator links for judging. Disable request body and access logging at the proxy. Do not cache chat or API paths.
4. From your Windows project run .\.venv\Scripts\python.exe official.py verify https://YOUR-OWN-APP-HOST with your real URL. This sends a disposable sandbox key to that host. Verify all roles in separate browser profiles, human takeover and persistence after a restart. Submit public repo and HTTPS app URLs. Disable ENABLE_EVAL when judging ends.

~~~powershell
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
~~~

## Evidence and boundaries

See [discovery](docs/discovery.md), [roles](docs/LOGIN.md), [API and checks](docs/integration.md), [sample scores](docs/results.json) and [walkthrough](docs/walkthrough.md). No real courier routing, payment collection, interactive voice bot or production messaging integration. The public evaluation API is for the sandbox only. Test data must remain synthetic. Before any real rollout add tenant-specific staff authorization, expiring customer links, retention controls, ingress abuse limits and a durable worker queue.

## Five-day submission record

Start on the first pilot day and push genuine changes on each of the five days. Use one repository, preserve its history and check the default branch in GitHub. A ZIP does not carry commit history. Suggested milestones are initial source and discovery, sandbox regressions, multilingual edge cases, deployment and incognito testing, then walkthrough and final verification. Record actual results as they happen.

Before each push run python preflight.py from the repository root. It inspects staged content and local reachable history without printing matched values. Also run a dedicated secret scanner such as Gitleaks with redaction across all refs. Pattern checks cannot prove that all secrets are absent. Revoke any exposed keys and remove sensitive history before publishing.

After deployment substitute the actual URLs and run the following in the clean source repo.

~~~powershell
python preflight.py --final --repo OWNER/Relay-NDR-Rescue --live https://YOUR-OWN-APP-HOST
~~~

The script checks anonymous HTTP access, remote mode, OpenAPI routes, public repo metadata, branch HEAD and local dates. Confirm the dates fall inside the contest window on the public default branch. In a new incognito session load the HTTPS root, sign in with the provisioned Judge account, complete a simulated conversation and sign out. Run the separate official.py verify command from the installed project to prove write-back. Record the actual URLs, test date, commit and result in the submission.
