"""Run from the project root. Provision one private sandbox on first use."""

import os, sys, httpx
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
os.environ.update(
    DEMO="false",
    LOCAL_REHEARSAL="false",
    ENABLE_EVAL="true",
    DB="official.db",
    SEED_DEMO="false",
    COOKIE_SECURE="false",
)
os.environ.pop("TMS_BASE_URL", None)
from tms import OFFICIAL, TMS, Failure
import tms

tms.base = os.environ["TMS_BASE_URL"] = OFFICIAL


def provision():
    r = httpx.post(
        OFFICIAL + "/v1/sandbox/tenants", json={"name": "Relay NDR pilot"}, timeout=45
    )
    r.raise_for_status()
    return r.json()["api_key"]


port = int(os.getenv("RELAY_PORT") or "8000")
local = f"http://127.0.0.1:{port}"


def serve():
    import socket

    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
    except OSError:
        raise SystemExit(
            f"Port {port} busy. Stop the old server or set RELAY_PORT=8010 in .env and run again."
        )

    path = Path("sandbox.key")
    key = path.read_text().strip() if path.exists() else os.getenv("TMS_API_KEY")
    if not key or key == "local-example":
        if Path("official.db").exists():
            raise SystemExit("Restore sandbox.key or set the original TMS_API_KEY.")
        key = provision()
        with path.open("x") as f:
            path.chmod(0o600)
            f.write(key)
        print("Private sandbox created. Keep sandbox.key out of Git.")
    os.environ["TMS_API_KEY"] = key
    next(TMS(key).pages(), [])
    print(f"Official feed connected. Open {local}", flush=True)
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=port, access_log=False)


def verify(origin):
    import agent
    from datetime import timedelta

    url = httpx.URL(origin)
    if (
        url.userinfo
        or url.query
        or url.fragment
        or url.path != "/"
        or not url.host
        or (url.scheme != "https" and origin != local)
    ):
        raise SystemExit("Use your own HTTPS app origin or the local default.")
    with httpx.Client(
        base_url=origin, timeout=140, trust_env=url.scheme == "https"
    ) as cl:
        if cl.get("/health").json().get("mode") != "remote":
            raise SystemExit("Start the official app first.")
        key = provision()
        t = TMS(key)
        row = next(
            r
            for page in t.pages()
            for r in page
            if r["reason_code"] == "CUSTOMER_NOT_REACHABLE"
        )
        path = "/api/eval/conversations"

        def post(route, payload):
            res = cl.post(route, json=payload)
            res.raise_for_status()
            data = res.json()
            if not isinstance(data["messages"], list):
                raise SystemExit("Invalid response")
            return data

        opened = post(path, dict(awb=row["awb"], tms_api_key=key))
        if not opened["messages"]:
            raise SystemExit("No opening")
        path += "/" + opened["conversation_id"] + "/messages"

        def count():
            s = t.request("/v1/shipments/" + row["awb"])
            return sum(e["event"] == "REATTEMPT_SCHEDULED" for e in s["timeline"])

        day = agent.today() + timedelta(days=1)
        if day.weekday() == 6:
            day += timedelta(days=1)
        post(path, {"text": str(day) + " morning"})
        if count() != 0:
            raise SystemExit("Unexpected early write")
        post(path, {"text": "yes"})
        post(path, {"text": "yes"})
        if count() != 1:
            raise SystemExit("Expected exactly one reattempt")
        print(
            "PASS: official sandbox read-back, both hooks, no early write, one reattempt after two confirmations."
        )


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["verify"]:
            verify(sys.argv[2] if len(sys.argv) > 2 else local)
        elif not sys.argv[1:]:
            serve()
        else:
            raise SystemExit("python official.py [verify [https://your-own-host]]")
    except httpx.HTTPStatusError as e:
        raise SystemExit(
            f"HTTP {e.response.status_code} on {e.request.url.host}. Check service and ENABLE_EVAL."
        )
    except (Failure, httpx.HTTPError, ValueError, KeyError, StopIteration):
        raise SystemExit(
            "Sandbox check failed. Check network, credentials and server status."
        )
