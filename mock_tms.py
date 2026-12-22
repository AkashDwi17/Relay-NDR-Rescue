"""Test fixture only. Synthetic local tenants and one dropped acknowledgement per operation."""

from fastapi import FastAPI, Header, HTTPException
import pilot, os

app = FastAPI()
rows = (
    list(pilot.rows("ndr_events"))
    if (pilot.root / "ndr_events.jsonl").exists()
    else [
        dict(
            awb="TEST001",
            ndr_id="TEST_NDR",
            reason_code="CUSTOMER_NOT_REACHABLE",
            brand="Demo",
            customer={"preferred_language": "en"},
        )
    ]
)
by_awb = {r["awb"]: r for r in rows}
writes = {}


@app.get("/v1/ndrs")
def feed(page: int = 1, limit: int = 50, x_api_key: str = Header()):
    return dict(items=rows[(page - 1) * limit : page * limit])


@app.get("/v1/shipments/{awb}")
def shipment(awb: str, x_api_key: str = Header()):
    if awb not in by_awb:
        raise HTTPException(404)
    return by_awb[awb]


@app.get("/v1/pincodes/{pin}")
def service(pin: str, x_api_key: str = Header()):
    return dict(serviceable=pin != "999999" and len(pin) == 6)


@app.post("/v1/shipments/{awb}/{action}")
def write(
    awb: str,
    action: str,
    body: dict,
    x_api_key: str = Header(),
    idempotency_key: str = Header(),
):
    shipment(awb, x_api_key)
    key = (x_api_key, idempotency_key)
    value = dict(awb=awb, action=action, body=body)
    if key in writes and writes[key] != value:
        raise HTTPException(409)
    if key not in writes:
        writes[key] = value
        if os.getenv("DROP_FIRST", "true") == "true":
            raise HTTPException(500, "Lost acknowledgement")
    return {"success": True}


@app.get("/receipts")
def receipts(x_api_key: str = Header()):
    return [v for (tenant, _), v in writes.items() if tenant == x_api_key]
