# Access to Relay

## Evaluators

On the [landing page](https://relay-ndr-rescue.onrender.com/), choose a **Continue as** button. Leave the staff form blank. Use fictional customer details.

| Button | What you can do |
|---|---|
| Operations | Work on assigned shipments in a dedicated official sandbox. Use Customer chat for customer replies and Take over for desk messages. |
| Admin | Review your workspace metrics and brand policies. This view is read-only. |
| Judge | Replay a multilingual scenario locally without changing sandbox shipments. |

Keep the same browser profile and cookies when switching roles. The two-hour workspace starts with up to 20 shipments. **Load more shipments** adds up to 15 at a time, capped at 50 and subject to sandbox availability. Exit workspace returns to the landing page. The cookie can still identify the workspace until expiry.

Automated tests use the [evaluation API](integration.md) with their own sandbox key. They do not use staff accounts or evaluator browser cookies.

## Staff accounts

Choose the role assigned to the email. The server verifies both the password and stored role. Dropdown changes never grant permissions. Accounts use distinct email addresses and passwords of 15 to 256 characters. The host operator manages them from the project directory.

~~~sh
python desk_auth.py create operations
python desk_auth.py reset operations
python desk_auth.py remove operations
~~~

Replace operations with admin or judge as needed. Reset and removal revoke existing sessions. OPS_TOKEN no longer grants desk access. Use separate browser profiles for simultaneous roles.

| Role | Purpose | Limits |
|---|---|---|
| Admin | Inspect feed health, reason counts, brand configuration, verified outcomes and spend. Open the operations desk and reconcile failed writes. | No automatic payout or refund controls. |
| Operations | Search shipments, read events, take over, reply, release, record verified delivery or return. | Cannot retry uncertain writes. |
| Judge | Explore scripted scenarios or enter fictional messages. Watch the pending action and simulated timeline. | No access to the live queue or external calls from replay. |

Judge is an optional demonstration. Automated grading uses the two public evaluation endpoints. A customer opens a private chat link without signing into the desk. Treat the entire link as a secret.
