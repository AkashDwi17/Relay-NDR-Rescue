"""Read-only remote diagnostics. Never print a key, customer or response body."""

import os
import httpx
from tms import base, TMS, Failure
from model import infer

if __name__ == "__main__":
    print(
        "Gemini",
        "not configured"
        if not (os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_MODEL"))
        else "classified test"
        if infer("please change address") == "address_update"
        else "unverified; check key/model",
    )
    if base.rstrip("/") != "https://d2fx6o52qv8n2b.cloudfront.net":
        raise SystemExit("Set TMS_BASE_URL to the official HTTPS origin in .env")
    try:
        r = httpx.get(base + "/", timeout=12)
        print("TMS docs HTTP", r.status_code)
        if not r.is_success:
            raise SystemExit("Sandbox unavailable. No writes attempted.")
        if not os.getenv("TMS_API_KEY"):
            raise SystemExit(
                "Docs reached. Configure a private sandbox key to verify the feed."
            )
        rows = next(TMS(os.environ["TMS_API_KEY"]).pages(), [])
        if not rows or not all(
            {"awb", "ndr_id", "reason_code", "brand"} <= row.keys() for row in rows
        ):
            raise SystemExit("No compatible feed rows.")
        print(
            "First feed page parsed:",
            len(rows),
            "rows. Write routes still need independent verification.",
        )
    except (Failure, httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
        raise SystemExit("TMS read failed. Check availability, auth and feed schema.")
