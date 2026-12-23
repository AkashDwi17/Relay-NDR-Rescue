"""Run locally once. Keep the new sandbox credential outside version control."""
from pathlib import Path
from official import provision
from tms import TMS, Failure
import httpx, os, sys

def setup():
    key_file = Path("review.key")
    if key_file.exists():
        key = key_file.read_text().strip()
    else:
        key = provision()
        with key_file.open("x") as out:
            out.write(key)
        key_file.chmod(0o600)
    if not key or key == os.getenv("TMS_API_KEY") or (
        Path("sandbox.key").exists() and Path("sandbox.key").read_text().strip()==key
    ):
        raise SystemExit("Separate evaluator credentials required. Check review.key.")
    if not next(TMS(key).pages(), []):
        raise SystemExit("No open evaluator shipments.")
    print("Evaluator sandbox verified. Copy review.key to REVIEW_TMS_KEY privately.")

def verify():
    # A fresh anonymous cookie jar. Never transmit local credentials.
    with httpx.Client(base_url="https://relay-ndr-rescue.onrender.com",
                      headers={"X-Relay":"desk"}, timeout=120) as session:
        def check(ok, message):
            if not ok:
                raise SystemExit("CHECK: " + message)
            print("PASS:",message)

        info=session.get("/health").raise_for_status().json()
        check(info.get("evaluator_access") and info.get("storage")=="postgresql"
              and info.get("evaluation_enabled"), "Evaluator access, PostgreSQL and evaluation hooks enabled")
        check(session.get("/api/cases").status_code==401, "Staff desk requires login")
        groups=[]
        for role in ("operations","admin","judge"):
            r=session.get("/api/review/"+role+"/cases").raise_for_status().json()
            check(r["user"]["role"]==role, role+" opens without staff credentials")
            groups.append([row["id"] for row in r["rows"]])
        check(groups[0] and groups[0]==groups[1] and not groups[2],"Operations and Admin share a private queue")
        check(session.get("/api/review/operations/chat/"+groups[0][0]).is_success,
              "Customer chat opens without a shipment write")


if __name__ == "__main__":
    try:
        if sys.argv[1:]==["verify"]:
            verify()
        elif not sys.argv[1:]:
            setup()
        else:
            raise SystemExit("Use setup_review.py [verify]")
    except (httpx.HTTPError,Failure,ValueError,KeyError):
        raise SystemExit("Evaluator sandbox unavailable. Check connectivity and retry.") from None
