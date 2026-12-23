"""Network smoke test using two isolated loopback HTTP servers."""

import os, subprocess, sys, time, uuid, sqlite3, json
from pathlib import Path
from contextlib import closing
from datetime import timedelta
import httpx
from cryptography.fernet import Fernet
import agent


ROOT = Path(__file__).resolve().parent
DB = ROOT / "smoke.db"
KEY = ROOT / "smoke.key"


def get_key():
    if not KEY.exists():
        if DB.exists() and DB.stat().st_size:
            raise SystemExit(
                "Restore the original smoke.key before using this smoke.db."
            )
        with KEY.open("xb") as file:
            KEY.chmod(0o600)
            file.write(Fernet.generate_key())
    key = KEY.read_bytes().strip()
    cipher = Fernet(key)
    if DB.exists() and DB.stat().st_size:
        with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as conn:
            first = conn.execute("SELECT content FROM cases LIMIT 1").fetchone()
            if first:
                cipher.decrypt(first[0])
    return key


def history(case_id=None):
    if not DB.exists():
        raise SystemExit("Run smoke.py first to create the database.")
    cipher = Fernet(get_key())
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as conn:
        count = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
        receipts = conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
        print(f"SQLite: {DB} | Cases: {count} | Write receipts: {receipts}")
        if case_id:
            rows = conn.execute(
                "SELECT content FROM cases WHERE id=?", (case_id,)
            ).fetchall()
            if not rows:
                raise RuntimeError("Test case missing after restart")
        else:
            rows = conn.execute(
                "SELECT content FROM cases ORDER BY rowid DESC LIMIT 20"
            )
        for (blob,) in rows:
            case = json.loads(cipher.decrypt(blob))
            action = case.get("outcome") or {}
            print(
                case["awb"],
                case["state"],
                action.get("action"),
                action.get("date"),
                action.get("slot"),
            )
            if case_id and (
                case["state"] != "Resolved" or action.get("action") != "reattempt"
            ):
                raise RuntimeError("Reattempt missing from saved case")


def run():
    base = "http://127.0.0.1:18090"
    desk = "http://127.0.0.1:18091"
    env = dict(
        os.environ,
        DATABASE_URL="", REQUIRE_POSTGRES="false", RELAY_ACCOUNTS_B64="", VOICE_MODE="off",
        DB=str(DB),
        DATA_KEY=get_key().decode(),
        OPS_TOKEN=uuid.uuid4().hex,
        DEMO="false",
        ENABLE_EVAL="true",
        TMS_BASE_URL=base,
        TMS_API_KEY="",
        LOOKUP="/v1/shipments/{awb}",
        AUTH_HEADER="X-API-Key",
        AUTH_PREFIX="",
        WRITE_REATTEMPT="/v1/shipments/{awb}/reattempt",
        DROP_FIRST="true",
        GEMINI_API_KEY="",
    )
    for k in list(env):
        if k.lower().endswith("_proxy"):
            env.pop(k)
    processes = []
    try:
        for module, port in [("mock_tms", 18090), ("main", 18091)]:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    module + ":app",
                    "--port",
                    str(port),
                    "--no-access-log",
                    "--log-level",
                    "error",
                ],
                env=env,
                cwd=ROOT,
            )
            processes.append(proc)
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Could not start " + module)
                try:
                    if httpx.get(
                        f"http://127.0.0.1:{port}/openapi.json", trust_env=False
                    ).is_success:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            else:
                raise TimeoutError(module)
        with httpx.Client(trust_env=False, timeout=20) as client:
            key = uuid.uuid4().hex
            headers = {"X-API-Key": key}
            awb = client.get(base + "/v1/ndrs", headers=headers).json()["items"][0][
                "awb"
            ]
            start = desk + "/api/eval/conversations"
            c = (
                client.post(start, json=dict(awb=awb, tms_api_key=key))
                .raise_for_status()
                .json()
            )
            assert c["messages"][0]["text"]
            url = start + "/" + c["conversation_id"] + "/messages"
            day = agent.today() + timedelta(days=1)
            if day.weekday() == 6:
                day += timedelta(days=1)
            for msg in [str(day) + " morning", "yes", "yes"]:
                client.post(url, json={"text": msg}).raise_for_status()
            result = client.get(base + "/receipts", headers=headers).json()
            assert result == [
                dict(
                    awb=awb,
                    action="reattempt",
                    body={"date": str(day), "slot": "morning"},
                )
            ], result
    finally:
        for proc in processes:
            proc.terminate()
            proc.wait()
    history(c["conversation_id"])
    print(
        "PASS: both evaluation endpoints, lost acknowledgement, repeated confirmation, exactly one reattempt."
    )


if __name__ == "__main__":
    if "--history" in sys.argv:
        history()
    else:
        run()
