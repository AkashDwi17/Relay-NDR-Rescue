"""Single-process per-tenant limiter. Dellivery v1.1 plus loopback simulator."""

import hashlib, random, time, os, threading, httpx
from collections import defaultdict, deque
from urllib.parse import quote
from dotenv import load_dotenv

load_dotenv()
OFFICIAL = "https://d2fx6o52qv8n2b.cloudfront.net"
base = os.getenv("TMS_BASE_URL", OFFICIAL).rstrip("/")


def official():
    return base == OFFICIAL


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


history = defaultdict(deque)
gate = threading.Lock()


def limit(key):
    q = history[digest(key)]
    while True:
        with gate:
            now = time.monotonic()
            while q and now - q[0] >= 60:
                q.popleft()
            if len(q) < 30:
                q.append(now)
                return
            delay = 60 - now + q[0]
        time.sleep(max(delay, 0.01))


class Failure(Exception):
    pass


class TMS:
    def __init__(self, key):
        self.key = key

    def request(self, path, payload=None, operation=None):
        headers = {
            os.getenv("AUTH_HEADER", "X-API-Key"): os.getenv("AUTH_PREFIX", "")
            + self.key
        }
        if official():
            headers = {"Authorization": "Bearer " + self.key}
        elif not (
            base.startswith("http://127.0.0.1:") or base.startswith("http://localhost:")
        ):
            raise Failure()
        if operation:
            headers["Idempotency-Key"] = operation
        for i in range(5):
            limit(self.key)
            wait = 2**i * 0.35 + random.random() * 0.25
            try:
                r = httpx.request(
                    "POST" if payload is not None else "GET",
                    base + path,
                    headers=headers,
                    json=payload,
                    timeout=22,
                )
                if r.status_code == 202 and operation:
                    raise Failure()
                if r.is_success:
                    value = r.json() if r.content else {}
                    if isinstance(value, dict) and (
                        value.get("success") is False or value.get("error")
                    ):
                        raise Failure()
                    return value
                if r.status_code == 429:
                    wait = max(wait, float(r.headers.get("Retry-After", 2)))
                elif r.status_code < 500 and r.status_code != 408:
                    raise Failure()
            except (httpx.HTTPError, ValueError):
                pass
            if i < 4:
                time.sleep(wait)
        raise Failure()

    def pages(self):
        seen = set()
        for page in range(1, 1001):
            if official():
                data = self.request(f"/v1/ndr?status=open&page={page}&per_page=50")
            else:
                data = self.request(
                    os.getenv("FEED", "/v1/ndrs?page={page}&limit=50").format(page=page)
                )
            rows = (
                data
                if isinstance(data, list)
                else data.get(
                    "items", data.get("data", data.get("events", data.get("ndrs")))
                )
            )
            if not isinstance(rows, list):
                raise Failure()
            if not rows:
                return
            marker = rows[0]["ndr_id"]
            if marker in seen:
                raise Failure()
            seen.add(marker)
            yield rows
            if official() and "next_page" in data:
                if data["next_page"] is None:
                    return
                if data["next_page"] != page + 1:
                    raise Failure()
                continue
            if (
                len(rows) < 50
                or isinstance(data, dict)
                and data.get("has_more") is False
            ):
                return

    def read(self, awb):
        if official():
            result = self.request("/v1/ndr?awb=" + quote(awb, safe=""))
            for row in result.get("data", []):
                if row.get("awb") == awb:
                    return row
            raise Failure()
        route = os.getenv("LOOKUP")
        if route:
            data = self.request(route.format(awb=quote(awb, safe="")))
            row = data.get("ndr", data.get("data", data))
            if row.get("awb") == awb:
                return row
        else:
            for rows in self.pages():
                for row in rows:
                    if row["awb"] == awb:
                        return row
        raise Failure()

    def pin(self, pin):
        if not self.key:
            return pin != "999999"
        r = self.request(os.getenv("PIN", "/v1/pincodes/{pin}").format(pin=pin))
        if not isinstance(r.get("serviceable"), bool):
            raise Failure()
        return r["serviceable"]

    def write(self, c, body, op):
        if not self.key:
            return
        a = body["action"]
        if official():
            payload = {k: v for k, v in body.items() if k != "action"}
            if a == "reattempt":
                payload["note"] = "Customer confirmed in chat"
            elif a == "address_update":
                if not c.get("city"):
                    raise Failure()
                payload["city"] = c["city"]
            elif a == "prepaid":
                payload = {"mode": "prepaid"}
            elif a == "rto":
                payload = {"reason": "Customer confirmed return"}
            elif a == "opt_out":
                payload = {}
            else:
                raise Failure()
            route = {
                "address_update": "address",
                "prepaid": "payment-mode",
                "opt_out": "opt-out",
            }.get(a, a)
            return self.request(
                "/v1/shipments/" + quote(c["awb"], safe="") + "/" + route, payload, op
            )
        path = os.getenv("WRITE_" + a.upper(), "/v1/shipments/{awb}/{action}").format(
            awb=quote(c["awb"], safe=""),
            ndr_id=quote(c["ndr"], safe=""),
            action=a.replace("_", "-"),
        )
        self.request(path, {k: v for k, v in body.items() if k != "action"}, op)
