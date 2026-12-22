# Upgrade an existing v2 or v3 project

Stop both local servers with Ctrl+C. Save custom edits. Download Relay-v4.zip to Downloads, then run these commands in PowerShell. Use a fresh extraction directory.

~~~powershell
Expand-Archive -LiteralPath "$HOME\Downloads\Relay-v4.zip" -DestinationPath D:\Relay-v4
Set-Location D:\Relay-NDR-v2
.\.venv\Scripts\python.exe D:\Relay-v4\install.py
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe official.py
~~~

The installer backs up replaced source files in a sibling folder, including brands.json. Merge any customized brand settings from that backup. It leaves your .env, keys, .venv, pilot files, accounts and shipment databases in place. The official run uses a separate official.db. It bypasses the previous mock base URL. Do not start port 8090. If you used a custom dummy TMS_API_KEY, clear it before first launch. Keep DATA_KEY or desk.key unchanged. A stale Gemini key should be revoked and replaced before enabling the model.

Open http://127.0.0.1:8000 and sign out of the old session. Press Ctrl+F5. Existing accounts keep their assigned role. Create only missing accounts using the steps in README.md. For an error about an existing account use reset with the correct role.

Open a second terminal in D:\Relay-NDR-v2 and run .\.venv\Scripts\python.exe official.py verify. If the sandbox is down, keep sandbox.key and retry later. For local testing use run.py check. A nonzero exit needs investigation. The check skips conversations if the pilot folder is absent, so fetch the pack first. Use a clean extracted folder for public Git rather than publishing your working directory.
