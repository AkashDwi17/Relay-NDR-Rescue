import time, os, json, threading, secrets, re, statistics
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Depends, Request, Response, APIRouter
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from cryptography.fernet import Fernet
from tms import TMS, Failure, digest
import agent, voice
import desk_auth
from datetime import date

lock = threading.RLock()
from storage import Store, StorageUnavailable
key = os.getenv("DATA_KEY")
if not key and os.getenv("DATABASE_URL"):
    raise RuntimeError("Keep your original DATA_KEY for PostgreSQL")
if not key:
    file = Path("desk.key")
    if not file.exists():
        file.write_bytes(Fernet.generate_key())
        file.chmod(0o600)
    key = file.read_bytes()
cipher = Fernet(key)
demo = os.getenv("DEMO", "true") == "true"
if demo and os.getenv("DATABASE_URL"):
    raise RuntimeError("Set DEMO=false for the PostgreSQL service")
db = Store(cipher)
interval = int(os.getenv("REMINDER_SECONDS", "1800"))


def encrypt(c):
    return cipher.encrypt(json.dumps(c, ensure_ascii=False).encode())


def decode(row):
    return json.loads(cipher.decrypt(row[0]))


def load(id):
    row = db.execute("select content from cases where id=?", (id,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown case")
    return decode(row)


# One process owns this case store. Keep only the queue projection in memory.
# Never cache conversations, contact data, addresses or TMS credentials here.
_queue = None


def projection(c):
    row = {k: c[k] for k in (
        "id", "awb", "brand", "state", "reason", "lang", "created",
        "ended", "final", "answered", "voice", "source", "review_owner", "alias"
    ) if k in c}
    if c["state"] == "Waiting" and not c.get("answered") and not c.get("silence_handled"):
        row["next_tick"] = c.get("reminded", c["created"]) + interval
    return dict(row, contacted=bool(c["messages"]), unattended=unclaimed(c),
                local=c["key"] == "local-example",
                outcome={"action": c["outcome"]["action"]} if c.get("outcome") else None)


def queue_snapshot():
    global _queue
    with lock:
        if _queue is None:
            items = (projection(decode(row)) for row in db.execute(
                "select content from cases order by rowid"))
            _queue = {row["id"]: row for row in items}
        return list(_queue.values())


def save_many(items):
    global _queue
    if not items:
        return
    values = ",".join(["(?,?,?,?,?)"] * len(items))
    args = []
    for c in items:
        args.extend((c["id"], c["event"], c["contact"], encrypt(c),
                     digest(digest(c["key"]) + c["awb"])))
    try:
        db.execute("insert into cases(id,event,contact,content,lookup) values " + values +
                   " on conflict(id) do update set content=excluded.content", tuple(args))
        db.commit()
    except StorageUnavailable:
        _queue = None
        raise
    if _queue is not None:
        for c in items:
            _queue[c["id"]] = projection(c)


def save(c):
    save_many([c])


def event(c, label):
    c["events"].append(dict(time=time.time(), label=label))


def add(c, text, role="Agent"):
    if text:
        c["messages"].append(dict(text=text, role=role, time=time.time()))
        if role == "Agent":
            purpose = ("Opening" if len(c["messages"]) == 1 else
                       "Confirmation requested" if c.get("pending") and c["state"] == "Waiting" else
                       "Update confirmed" if c["state"] == "Resolved" else
                       "Reminder" if text == agent.say(c, "reminder") else "Agent reply")
            event(c, purpose + " · " + c["lang"].upper())
        else:
            count = sum(m["role"] == role for m in c["messages"])
            event(c, f"{role} message · {count}")


def start(row, key="", source="desk"):
    with lock:
        tenant = digest(key)
        uid = digest(tenant + row["ndr_id"])
        old = db.execute("select content from cases where event=?", (uid,)).fetchone()
        if old:
            return decode(old)
        c = new_case(row, key, source, tenant, uid)
        blocked = db.execute("select 1 from blocked where contact=?", (c["contact"],)).fetchone()
        open_case(c, blocked)
        save(c)
        return c


def new_case(row, key, source, tenant, uid):
    customer = row.get("customer") or {}
    contact = digest(
        tenant
        + (re.sub(r"\D", "", customer.get("phone") or "")[-10:] or row["awb"])
    )
    lang = customer.get("preferred_language")
    c = dict(
        id=secrets.token_urlsafe(24),
        event=uid,
        contact=contact,
        key=key,
        source=source,
        voice_match=voice.match(customer.get("phone")),
        city=(row.get("address") or {}).get("city", ""),
        awb=row["awb"],
        ndr=row["ndr_id"],
        brand=row["brand"],
        reason=row["reason_code"],
        lang=lang if lang in agent.langs else "hi",
        state="Waiting",
        messages=[],
        events=[],
        created=time.time(),
        outcome=None,
    )
    return c


def open_case(c, blocked):
    event(c, "NDR received")
    if blocked:
        c["state"] = "Opted out"
    else:
        add(c, agent.opening(c))


def ingest_page(rows, key):
    # Skip known NDRs without overwriting local resolutions on a new poll.
    if not rows:
        return
    tenant = digest(key)
    incoming = {digest(tenant + r["ndr_id"]): r for r in rows}
    with lock:
        marks = ",".join("?" for _ in incoming)
        existing = db.execute("select event from cases where event in (" + marks + ")",
                              tuple(incoming)).fetchall()
        for (uid,) in existing:
            incoming.pop(uid, None)
        if not incoming:
            return
        items = [new_case(row,key,"desk",tenant,uid) for uid,row in incoming.items()]
        contacts = tuple(c["contact"] for c in items)
        marks = ",".join("?" for _ in contacts)
        blocked = {r[0] for r in db.execute(
            "select contact from blocked where contact in (" + marks + ")", contacts)}
        for c in items:
            open_case(c, c["contact"] in blocked)
        save_many(items)


def commit(c):
    w = c["write"]
    a = w["action"]
    op = digest(c["event"] + json.dumps(w, sort_keys=True))
    stop = a == "opt_out"
    if stop:
        db.execute("insert into blocked values(?) on conflict do nothing", (c["contact"],))
        for row in db.execute(
            "select content from cases where contact=? and id<>?",
            (c["contact"], c["id"]),
        ).fetchall():
            other = decode(row)
            other["state"] = "Opted out"
            event(other, "Contact suppressed")
            save(other)
    c["state"] = "Syncing"
    event(c, "Write requested · " + a)
    save(c)
    try:
        TMS(c["key"]).write(c, w, op)
    except Failure:
        c["state"] = "Review"
        event(c, "Write unverified · retry with same key")
        if not stop:
            add(c, agent.say(c, "partial" if c.get("accepted_slot") else "ops"))
    else:
        db.execute("insert into receipts values(?,?) on conflict do nothing", (op, encrypt(w)))
        c["outcome"] = c.pop("write")
        c["state"] = "Opted out" if stop else "Resolved"
        c["ended"] = time.time()
        event(
            c,
            ("Sandbox" if c["key"] and not demo else "Simulator") + " accepted · " + a,
        )
        if not stop and c.get("next_write"):
            # Persist the accepted slot before attempting payment. A manual
            # retry of the second request must never resubmit the first.
            c["accepted_slot"] = c.pop("outcome")
            c["write"] = c.pop("next_write")
            c.pop("ended", None)
            return commit(c)
        if not stop:
            if c.get("accepted_slot"):
                c["outcome"] = dict(c.pop("accepted_slot"), payment="prepaid")
                add(c, agent.say(c,"both_done"))
            else:
                add(c, agent.say(c, "done"))
    if stop and not c.get("ack"):
        add(c, agent.say(c, "opt_out"))
        c["ack"] = True
    save(c)


def messages(c, n=0):
    return [{"text": m["text"]} for m in c["messages"][n:] if m["role"] != "Customer"]


def unclaimed(c):
    # Also recognize existing timed-out cases saved before the upgrade.
    return (
        c["state"] == "Human"
        and c.get("last") == "no_reply"
        and not c.get("answered")
        and not c.get("desk_owned")
        and not any(m["role"] == "Desk" for m in c["messages"])
    )


def deliver(id, text, seen_messages=None):
    with lock:
        c = load(id)
        if (
            c["state"] == "Opted out"
            or c.get("ack")
            or db.execute(
                "select 1 from blocked where contact=?", (c["contact"],)
            ).fetchone()
        ):
            return []
        if c["state"] in [
            "Resolved",
            "Closed",
            "Review",
            "Syncing",
        ] and not agent.is_stop(text):
            return []
        if (seen_messages is not None and seen_messages != len(c["messages"])
                and not agent.is_stop(text)):
            raise HTTPException(409, "Chat updated. Review the latest message before replying.")
        if unclaimed(c) and not agent.is_stop(text):
            c["state"] = "Waiting"
            c.pop("last", None)
            event(c, "Late customer reply · automation resumed")
        add(c, text, "Customer")
        n = len(c["messages"])
        c["answered"] = True
        try:
            reply = agent.turn(c, text, TMS(c["key"]).pin)
        except Failure:
            c["state"] = "Human"
            event(c, "PIN lookup unavailable")
            reply = agent.say(c, "ops")
        if c.get("last") == "received" and reply:
            event(c,"Customer reports receipt · verify with operations")
        if c.get("write"):
            commit(c)
        else:
            add(c, reply)
            if c.get("selected_slot"):
                event(c, "Awaiting payment choice · delivery not submitted")
            elif c.get("pending"):
                event(c, "Awaiting confirmation · " + c["pending"]["action"])
            save(c)
        return messages(c, n)


def tick(c, now):
    if (
        c["state"] != "Waiting"
        or c.get("answered")
        or c.get("silence_handled")
        or now - c.get("reminded", c["created"]) < interval
    ):
        return False
    if "reminded" in c:
        c["state"] = "Human"
        c["silence_handled"] = True
        c["last"] = "no_reply"
        event(c, "No reply · assigned to desk")
    else:
        c["reminded"] = now
        add(c, agent.say(c, "reminder"))
        event(c, "Single reminder")
    return True


def voice_fallback(case_id):
    # Reload under the same lock as STOP and persist a reservation before the only POST.
    with lock:
        c = load(case_id)
        if (
            c.get("review_owner") or not voice.eligible(c)
            or db.execute(
                "select 1 from blocked where contact=?", (c["contact"],)
            ).fetchone()
        ):
            return
        c["voice"] = "Reserved"
        event(c, "Voice · reserved · " + voice.script(c["lang"])[0])
        save(c)
        c["voice"] = voice.send(c)
        event(c, "Voice · " + c["voice"])
        save(c)


def timer(stop):
    while not stop.wait(5):
        try:
            with lock:
                now = time.time()
                ids = [row["id"] for row in queue_snapshot() if row.get("next_tick", float("inf")) <= now]
            for i in range(0, len(ids), 50):
                if stop.is_set():
                    return
                batch = ids[i:i+50]
                with lock:
                    marks = ",".join("?" for _ in batch)
                    rows = db.execute("select content from cases where id in (" + marks + ")", tuple(batch))
                    changed = [c for c in map(decode, rows) if tick(c, time.time())]
                    save_many(changed)
                for c in changed:
                    if not stop.is_set() and voice.eligible(c):
                        voice_fallback(c["id"])
        except StorageUnavailable:
            print("Storage unavailable. Reminder check will retry.")


feed_status = {
    "status": "Local dataset"
    if demo
    else ("Starting" if os.getenv("TMS_API_KEY") else "No polling key"),
    "pages": 0,
}


def poll(stop):
    while not stop.is_set():
        try:
            key = os.environ["TMS_API_KEY"]
            feed_status.update(status="Polling", pages=0)
            for rows in TMS(key).pages():
                if stop.is_set():
                    return
                feed_status["pages"] += 1
                ingest_page(rows, key)
                if stop.wait(2.6):
                    return
            feed_status.update(status="Synced")
        except (Failure, StorageUnavailable, ValueError, KeyError, TypeError):
            feed_status.update(status="Retry pending")
            print("Feed unavailable. Check TMS configuration.")
        stop.wait(180)


def seed():
    for i, r in enumerate(
        [
            "CUSTOMER_NOT_REACHABLE",
            "ADDRESS_ISSUE",
            "COD_NOT_READY",
            "CUSTOMER_REFUSED",
            "FUTURE_DELIVERY_REQUESTED",
            "ADDRESS_ISSUE",
            "CUSTOMER_NOT_REACHABLE",
            "COD_NOT_READY",
        ]
    ):
        awb = f"DEMO{71021 + i}"
        start(
            dict(
                awb=awb,
                ndr_id=awb,
                brand=["Wakefit", "Plum", "boAt", "Bewakoof"][i % 4],
                reason_code=r,
                customer={"preferred_language": ["en", "hinglish", "hi", "ta"][i % 4]},
            )
        )


@asynccontextmanager
async def lifespan(app):
    if (
        demo
        and os.getenv("LOCAL_REHEARSAL") == "true"
        and os.getenv("TMS_BASE_URL") == "http://127.0.0.1:8090"
    ):
        import pilot

        for row in pilot.rows("ndr_events"):
            start(row, "local-example")
    elif demo and os.getenv("SEED_DEMO", "true") == "true":
        seed()
    stop = threading.Event()
    for fn in [timer] + ([poll] if os.getenv("TMS_API_KEY") and not demo else []):
        threading.Thread(target=fn, args=(stop,), daemon=True).start()
    yield
    stop.set()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    return JSONResponse({"detail": "Invalid input"}, 422)


@app.exception_handler(StorageUnavailable)
async def storage_unavailable(request: Request, exc):
    return JSONResponse({"detail":"Storage unavailable. Try again later."}, 503)


@app.exception_handler(Failure)
async def unavailable(req, exc):
    return JSONResponse({"detail": "TMS unavailable or shipment missing"}, 502)


app.include_router(desk_auth.router)


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def samples():
    now = int(time.time() // 600) * 600
    out = []
    for i, (reason, first, second) in enumerate(
        [
            (
                "CUSTOMER_NOT_REACHABLE",
                "When can we try again?",
                "Tomorrow morning, please.",
            ),
            (
                "ADDRESS_ISSUE",
                "Please share the updated address and PIN.",
                "Can I add a landmark?",
            ),
            ("COD_NOT_READY", "Would you like a prepaid link?", "Yes, please."),
        ]
    ):
        out.append(
            dict(
                id=f"sample-{i}",
                awb=f"SAMPLE-{101 + i}",
                brand="Demo Store",
                lang="en",
                reason=reason,
                state="Waiting",
                messages=[
                    dict(role="Agent", text=first, time=now - 90),
                    dict(role="Customer", text=second, time=now - 30),
                ],
                events=[
                    dict(label="NDR received", time=now - 100),
                    dict(label="Customer replied", time=now - 30),
                ],
                created=now - 100,
                outcome=None,
            )
        )
    return out


from collections import Counter


def overview(cs):
    retried = [
        c
        for c in cs
        if (c.get("outcome") or {}).get("action") == "reattempt" and c.get("final")
    ]
    return dict(
        states=Counter(c["state"] for c in cs),
        reasons=Counter(c["reason"] for c in cs),
        actions=Counter(c["outcome"]["action"] for c in cs if c["outcome"]),
        completed=len(retried),
        successful=sum(c["final"] == "delivered" for c in retried),
        brands=len({c["brand"] for c in cs}),
        unclaimed=sum(c["unattended"] for c in cs),
        reminder_seconds=interval,
        replied=sum(bool(c.get("answered")) for c in cs),
        feed=feed_status.copy(),
        voice_mode=voice.mode(),
        voice_counts=Counter(c["voice"] for c in cs if c.get("voice")),
        tms="Simulator" if demo else "Official sandbox",
        brands_config=agent.brands,
    )


class Replay(BaseModel):
    silence: bool = False
    reason: str = Field(max_length=60)
    language: str = Field(max_length=10)
    turns: list[str] = Field(max_length=12)


@app.post("/api/judge/replay")
def replay(body: Replay, user=Depends(desk_auth.identity)):
    if user["role"] != "judge":
        raise HTTPException(403, "Judge account required")
    if (
        body.language not in agent.langs
        or body.reason
        not in [
            "CUSTOMER_NOT_REACHABLE",
            "FUTURE_DELIVERY_REQUESTED",
            "ADDRESS_ISSUE",
            "COD_NOT_READY",
            "CUSTOMER_REFUSED",
        ]
        or any(len(t) > 400 or not t.strip() for t in body.turns)
    ):
        raise HTTPException(400, "Invalid scenario")
    c = dict(
        sandbox_demo=True,
        reply_language=body.language,
        reason=body.reason,
        lang=body.language,
        brand="Demo Store",
        state="Waiting",
        messages=[],
        events=[],
    )
    event(c, "Simulated NDR")
    add(c, agent.opening(c))
    if body.silence and not body.turns:
        c["created"] = 0
        tick(c, interval)
        tick(c, interval * 2)
        event(c, "Simulated voice · " + voice.script(c["lang"])[0])
    for line in body.turns:
        if c["state"] != "Waiting":
            break
        add(c, line, "Customer")
        reply = agent.turn(c, line, lambda pin: pin != "999999")
        if c.get("write"):
            stop = c["write"]["action"] == "opt_out"
            c["state"] = "Opted out" if stop else "Resolved"
            event(c, "Simulated write · " + c["write"]["action"])
            if c.pop("next_write",None):
                c["write"]["payment"]="prepaid"
                event(c,"Simulated write · prepaid")
            reply = agent.say(c, "opt_out") if stop else {
                "en": "Simulation complete. No shipment was changed.",
                "hi": "अभ्यास पूरा हुआ। असली डिलीवरी में कोई बदलाव नहीं हुआ।",
                "hinglish": "Simulation complete. Asli delivery mein koi badlav nahi hua.",
                "ta": "சோதனை முடிந்தது. உண்மையான டெலிவரியில் மாற்றம் இல்லை.",
            }[c["lang"]]
        elif c.get("pending"):
            event(c, "Awaiting confirmation")
        add(c, reply)
    return dict(
        messages=c["messages"],
        voice_preview=voice.script(c["lang"])
        if body.silence and not body.turns
        else None,
        events=c["events"],
        state=c["state"],
        outcome=c.get("write"),
        decision=(c.get("write") or {}).get("action") or ("awaiting_confirmation" if c.get("pending") else c.get("last", "waiting")),
        language=c["lang"],
        pending=None if c.get("write") else (c.get("pending") or c.get("selected_slot")),
    )


class Text(BaseModel):
    text: str = Field(min_length=1, max_length=1500, pattern=r"\S")


class Begin(BaseModel):
    awb: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    tms_api_key: str = Field(pattern=r"^[!-~]{1,300}$")


eval_enabled = os.getenv("ENABLE_EVAL") == "true"
if eval_enabled:

    @app.post("/api/eval/conversations")
    def begin(body: Begin):
        if body.tms_api_key == reviewer_key():
            raise HTTPException(403, "Reserved reviewer tenant")
        uid = digest(digest(body.tms_api_key) + body.awb)
        with lock:
            match = db.execute(
                "SELECT content FROM cases WHERE lookup=? ORDER BY rowid DESC LIMIT 1",
                (uid,),
            ).fetchone()
        c = (
            decode(match)
            if match
            else start(
                TMS(body.tms_api_key).read(body.awb),
                body.tms_api_key,
                "desk"
                if body.tms_api_key == os.getenv("TMS_API_KEY")
                else "evaluation",
            )
        )
        return dict(
            conversation_id=c["id"],
            messages=[]
            if c["state"] == "Opted out" or c.get("ack")
            else messages(c)[:1],
        )

    @app.post("/api/eval/conversations/{id}/messages")
    def send(id: str, body: Text):
        return dict(messages=deliver(id, body.text))


@app.get("/health")
def health():
    return {
        "mode": "rehearsal"
        if os.getenv("LOCAL_REHEARSAL") == "true"
        else "demo"
        if demo
        else "remote",
        "evaluation_enabled": eval_enabled,
        "storage": "postgresql" if db.pg else "sqlite",
        "public_demo": public_demo(),
        "evaluator_access": bool(reviewer_key()),
        "feed_status": feed_status["status"],
    }


@app.get("/api/cases")
def cases(user=Depends(desk_auth.identity)):
    cs = samples() if user["role"] == "judge" else queue_snapshot()
    # Keep isolated evaluation keys out of the operational cohort.
    if user["role"] != "judge":
        cs = [
            c
            for c in cs
            if c.get("source") != "evaluation"
            and not (
                os.getenv("LOCAL_REHEARSAL") == "true" and not c["local"]
            )
        ]
    return dashboard(cs, user)


def dashboard(cs, user, preview=False):
    durations = [
        c["ended"] - c["created"]
        for c in cs
        if c.get("ended") and c["state"] == "Resolved"
    ]
    cost = None if preview or user["role"] == "judge" else os.getenv("PILOT_COST_INR")
    recovered = sum(
        (c["outcome"] or {}).get("action") in ["reattempt", "prepaid", "address_update"]
        for c in cs
    )
    delivered = sum(c.get("final") == "delivered" for c in cs)
    returned = sum(c.get("final") == "returned" for c in cs)
    return dict(
        delivered=delivered,
        overview=overview(cs) if user["role"] == "admin" else None,
        returned=returned,
        cost=round(float(cost) / delivered, 2) if cost and delivered and re.fullmatch(r"\d{1,12}(?:\.\d{1,4})?", cost) else None,
        user=user,
        rows=[
            {k: c[k] for k in ("id", "brand", "awb", "lang", "reason", "state")}
            for c in cs
        ],
        contacted=sum(c.get("contacted", bool(c.get("messages"))) for c in cs),
        resolved=len(durations),
        rescued=recovered,
        median=round(statistics.median(durations)) if durations else None,
        demo=demo,
        rehearsal=os.getenv("LOCAL_REHEARSAL") == "true",
    )


@app.get("/api/cases/{id}")
def detail(id: str, user=Depends(desk_auth.identity)):
    if user["role"] == "judge":
        c = next((x for x in samples() if x["id"] == id), None)
        if not c:
            raise HTTPException(404, "Unknown case")
    else:
        with lock:
            c = load(id)
    if c.get("source") == "evaluation":
        raise HTTPException(404, "Unknown case")
    return case_view(c)


def case_view(c):
    c["unclaimed"] = unclaimed(c)
    c["proposal"] = (c.get("pending") or {}).get("action") if c["state"] == "Waiting" else None
    if c.get("selected_slot") and c["state"] == "Waiting":
        c["proposal"] = "payment_choice"
    c.setdefault("final", None)
    return {
        k: c[k]
        for k in (
            "final",
            "unclaimed",
            "proposal",
            "messages",
            "events",
            "state",
            "outcome",
            "awb",
            "brand",
            "lang",
            "reason",
            "id",
        )
    }


@app.post("/api/cases/{id}/{action}")
def manage(id: str, action: str, body: Text, user=Depends(desk_auth.identity)):
    if user["role"] == "judge" or (action == "retry" and user["role"] != "admin"):
        raise HTTPException(403, "Access denied")
    with lock:
        c = load(id)
        if c.get("source") == "evaluation":
            raise HTTPException(404, "Unknown case")
        desk_action(c, action, body, allow_retry=True)
        save(c)
        return {"state": c["state"]}


def desk_action(c, action, body, allow_retry=False):
    if action == "take" and c["state"] == "Waiting":
        c["state"] = "Human"
        agent.clear_plan(c)
        c["desk_owned"] = True
        event(c, "Desk took over")
    elif action == "release" and c["state"] == "Human":
        c["state"] = "Waiting"
        if "reminded" in c:
            c["silence_handled"] = True
        c.pop("desk_owned", None)
        c.pop("last", None)
        event(c, "Automation resumed")
    elif action == "reply" and c["state"] == "Human":
        if agent.restricted_offer(body.text) or re.search("free|मुफ्त|இலவச", body.text, re.I):
            raise HTTPException(400, "Offer restricted")
        c["desk_owned"] = True
        add(c, body.text, "Desk")
    elif action == "retry" and allow_retry and c["state"] in ["Review", "Syncing"]:
        w = c["write"]
        if w["action"] == "reattempt" and not agent.valid(
            date.fromisoformat(w["date"]), agent.today()
        ):
            raise HTTPException(
                409, "Slot expired. Reconcile with courier before rescheduling."
            )
        commit(c)
    elif (
        action in ("delivered", "returned")
        and c["state"] == "Resolved"
        and not c.get("final")
        and c["outcome"]["action"] != "rto"
    ):
        c["final"] = action
        event(c, ("Evaluator recorded sandbox result · " if c.get("review_owner")
                  else "Desk verified courier result · ") + action)
    else:
        raise HTTPException(409, "Action unavailable")


class CustomerText(Text):
    seen_messages: int | None = Field(default=None, ge=0)


class LanguageChoice(BaseModel):
    language: str = Field(max_length=10)


def choices(c):
    allowed = agent.policy(c).get("languages", agent.langs)
    return [lang for lang in agent.langs if lang in allowed]


def localize_prompt(c):
    # Render the current prompt locally without changing the audit transcript.
    history = c["messages"]
    if (c.get("reply_language") and c["state"] == "Waiting"
            and history and history[-1]["role"] == "Agent"):
        if c.get("pending"):
            prompt = agent.confirmation(c)
        elif len(history) == 1:
            prompt = agent.opening(c)
        elif c.get("last") in agent.copy:
            prompt = agent.say(c, c["last"])
        elif c.get("reminded") and not c.get("answered"):
            prompt = agent.say(c, "reminder")
        else:
            prompt = history[-1]["text"]
        history[-1]["display"] = prompt


@app.post("/api/chat/{id}/language")
def choose_language(id: str, body: LanguageChoice):
    with lock:
        c = load(id)
        if c["state"] not in ("Waiting", "Human") or c.get("ack") or db.execute(
            "select 1 from blocked where contact=?", (c["contact"],)
        ).fetchone():
            raise HTTPException(409, "Chat is no longer active")
        if set_language(c, body):
            save(c)
        return {"language": body.language}


def set_language(c, body):
    lang = body.language
    if lang != "auto" and lang not in choices(c):
        raise HTTPException(422, "Unsupported language")
    if lang != c.get("reply_language", "auto"):
        if lang == "auto":
            c.pop("reply_language", None)
        else:
            c["reply_language"] = c["lang"] = lang
            localize_prompt(c)
        event(c, "Customer selected language · " + lang.upper())
        return True
    return False


@app.get("/api/chat/{id}")
def chat(id: str):
    with lock:
        c = load(id)
    return chat_view(c)


def chat_view(c):
    history = [dict(m, text=m.get("display", m["text"])) for m in c["messages"]]
    return dict(brand=c["brand"], state=c["state"], messages=history, awb=c["awb"],
                confirming=bool(c.get("pending")) and c["state"] == "Waiting",
                lang=c["lang"], language=c.get("reply_language", "auto"), languages=choices(c))


@app.post("/api/chat/{id}")
def customer(id: str, body: CustomerText):
    return dict(messages=deliver(id, body.text, body.seen_messages))


@app.get("/")
def index():
    return FileResponse("static/index.html")


app.mount("/static", StaticFiles(directory="static"))

# Public walkthrough. No staff identity, case lookup, model, TMS key or voice provider.
from collections import OrderedDict
from copy import deepcopy


def public_demo():
    return os.getenv("PUBLIC_DEMO", "false").lower() == "true"


def require_preview(request: Request):
    if not public_demo() or request.headers.get("X-Relay") != "desk":
        raise HTTPException(404, "Demo unavailable")


preview = APIRouter(prefix="/api/preview", dependencies=[Depends(require_preview)])
visitors = OrderedDict()
preview_lock = threading.RLock()
preview_ttl = 1800


def synthetic_turn(c, text):
    add(c, text, "Customer")
    c["answered"] = True
    reply = agent.turn(c, text, lambda pin: pin != "999999")
    if c.get("write"):
        c["outcome"] = c.pop("write")
        stopped = c["outcome"]["action"] == "opt_out"
        c["state"] = "Opted out" if stopped else "Resolved"
        c["ended"] = time.time()
        event(c, "Simulated write · " + c["outcome"]["action"])
        if c.pop("next_write",None):
            c["outcome"]["payment"]="prepaid"
            event(c,"Simulated write · prepaid")
        reply = agent.say(c, "opt_out" if stopped else "done")
    elif c.get("pending"):
        event(c, "Awaiting confirmation · " + c["pending"]["action"])
    add(c, reply)


def fiction():
    rows = {}
    for i, (reason, lang) in enumerate([
        ("CUSTOMER_NOT_REACHABLE", "hi"), ("ADDRESS_ISSUE", "en"),
        ("COD_NOT_READY", "ta"), ("CUSTOMER_REFUSED", "hinglish"),
        ("FUTURE_DELIVERY_REQUESTED", "en"), ("COD_NOT_READY", "en"),
        ("CUSTOMER_REFUSED", "en"), ("CUSTOMER_NOT_REACHABLE", "en"),
    ]):
        key = f"example-{i+1}"
        c = dict(id=key, awb=f"DEMO-{101+i}", brand=["Demo Store", "Sample Home"][i%2],
                 created=time.time(), messages=[], events=[], state="Waiting",
                 lang=lang, reason=reason, sandbox_demo=True, outcome=None, final=None)
        event(c, "Simulated NDR")
        add(c, agent.opening(c))
        if i in (5,6):
            synthetic_turn(c, "pay online" if i==5 else "return it")
            synthetic_turn(c, "yes")
            if i==5 and c["state"]=="Resolved":
                c["final"]="delivered"
                event(c,"Simulated courier delivery")
        if i==7:
            desk_action(c,"take",Text(text="take"))
        rows[key]=c
    return rows


def visitor(request: Request, response: Response, reset=False):
    # Called under preview_lock. Only server-generated cookies identify a workspace.
    now = time.monotonic()
    while visitors and next(iter(visitors.values()))[0] <= now:
        visitors.popitem(last=False)
    token = request.cookies.get("relay_preview")
    old = visitors.pop(token, None)
    if old is None:
        token = secrets.token_urlsafe(32)
    rows = fiction() if reset or old is None else old[1]
    visitors[token] = (now + preview_ttl, rows)
    while len(visitors) > 100:
        visitors.popitem(last=False)
    response.set_cookie("relay_preview", token, path="/api/preview", httponly=True,
                        secure=os.getenv("COOKIE_SECURE") == "true", samesite="lax", max_age=preview_ttl)
    return rows


def fixture(request, response, id):
    c = visitor(request, response).get(id)
    if not c:
        raise HTTPException(404, "Unknown demo shipment")
    return c


@preview.get("/{role}/cases")
def preview_cases(role: str, request: Request, response: Response):
    if role not in ("admin", "operations", "judge"):
        raise HTTPException(404)
    with preview_lock:
        rows = [] if role == "judge" else deepcopy(list(visitor(request,response).values()))
    for c in rows:
        c["unattended"] = False
    data = dashboard(rows, {"role":role,"email":"preview@example.invalid"}, preview=True)
    data.update(demo=True, rehearsal=False)
    if data["overview"]:
        data["overview"].update(feed={"status":"Simulation","pages":1},tms="Fictional data",
                                voice_mode="off",brands_config={})
    return data


@preview.post("/judge/replay")
def preview_replay(body: Replay):
    return replay(body, {"role":"judge"})


@preview.post("/reset")
def preview_reset(request: Request, response: Response):
    with preview_lock:
        visitor(request,response,True)
    return {"reset":True}


@preview.get("/cases/{id}")
def preview_case(id: str, request: Request, response: Response):
    with preview_lock:
        return case_view(deepcopy(fixture(request,response,id)))


@preview.post("/cases/{id}/{action}")
def preview_manage(id: str, action: str, body: Text, request: Request, response: Response):
    with preview_lock:
        c = fixture(request,response,id)
        if len(c["events"]) >= 120:
            raise HTTPException(409, "Reset the demo to continue")
        desk_action(c,action,body)
        return {"state":c["state"]}


@preview.get("/chat/{id}")
def preview_chat(id: str, request: Request, response: Response):
    with preview_lock:
        return chat_view(deepcopy(fixture(request,response,id)))


@preview.post("/chat/{id}/language")
def preview_language(id: str, body: LanguageChoice, request: Request, response: Response):
    with preview_lock:
        c = fixture(request,response,id)
        if c["state"] not in ("Waiting","Human") or len(c["events"]) >= 120:
            raise HTTPException(409,"Reset the demo to continue")
        set_language(c, body)
        return {"language":body.language}


@preview.post("/chat/{id}")
def preview_reply(id: str, body: CustomerText, request: Request, response: Response):
    with preview_lock:
        c = fixture(request,response,id)
        if c["state"]=="Opted out":
            return {"messages":[]}
        n = len(c["messages"])
        if not agent.is_stop(body.text):
            if c["state"] not in ("Waiting","Human") or len(c["events"]) >= 120:
                raise HTTPException(409,"Reset the demo to continue")
            if body.seen_messages is not None and body.seen_messages != n:
                raise HTTPException(409,"Review the latest message before replying")
        synthetic_turn(c,body.text)
        return {"messages":messages(c,n)}


app.include_router(preview)


# Evaluator access uses a separate official tenant and never creates staff sessions.
# Each browser gets a signed, expiring capability. Internal conversation IDs
# (also used as bearer links by the customer channel) never leave these routes.
import tms as transport
from cryptography.fernet import InvalidToken
from collections import deque

review_lock = threading.Lock()
review_pool = {}
review_initial = 20
review_max = 50
review_tenant = None
review_starts = deque()
review_ttl = 7200


def reviewer_key():
    value = os.getenv("REVIEW_TMS_KEY", "").strip()
    if (not transport.official() or demo or not value
            or value == os.getenv("TMS_API_KEY", "").strip()):
        return ""
    return value


def require_review(request: Request):
    if not reviewer_key() or request.headers.get("X-Relay") != "desk":
        raise HTTPException(404, "Evaluator access unavailable")


review = APIRouter(prefix="/api/review", dependencies=[Depends(require_review)])


def review_owner(request):
    try:
        raw = cipher.decrypt(request.cookies.get("relay_review","").encode(), ttl=review_ttl)
    except InvalidToken:
        return None
    if not raw.startswith(b"review:"):
        return None
    return digest(reviewer_key() + raw.hex())


def review_rows(owner):
    return [row for row in queue_snapshot() if row.get("review_owner") == owner] if owner else []


def review_pages(client):
    # The pilot often groups failure reasons. Sample across the 2,000-event
    # pack, then fall back to normal pagination for smaller or depleted feeds.
    pages = client.pages()
    first = next(pages, [])
    yield first
    if len(first) == 50:
        for number in (18, 27, 32, 38):
            try:
                data = client.request(f"/v1/ndr?status=open&page={number}&per_page=50")
            except Failure:
                break
            rows = data.get("data", []) if isinstance(data,dict) else data
            if not isinstance(rows,list) or not rows:
                break
            yield rows
    if len(review_pool) < review_initial:
        yield from pages


def assign_review(request, response, expand=False):
    global review_tenant
    owner = review_owner(request)
    rows = review_rows(owner)
    if rows and not expand:
        return rows
    if expand and not rows:
        raise HTTPException(409,"Workspace expired. Reload Operations.")
    # Serialize only new allocations. A visitor cannot select an arbitrary AWB.
    with review_lock:
        rows = review_rows(owner)
        count = min(15, review_max-len(rows)) if expand else review_initial
        if count <= 0:
            return rows
        now = time.monotonic()
        while review_starts and review_starts[0] < now - 60:
            review_starts.popleft()
        if len(review_starts) >= 12:
            raise HTTPException(429,"Please wait a minute or try Judge.")
        review_starts.append(now)
        key = reviewer_key()
        tenant = digest(key)
        if tenant != review_tenant:
            review_pool.clear()
            review_tenant = tenant
        if len(review_pool)<count:
            for page in review_pages(TMS(key)):
                candidates = {digest(tenant + r["ndr_id"]):r for r in page}
                if not candidates:
                    continue
                with lock:
                    marks = ",".join("?" for _ in candidates)
                    used = db.execute("select event from cases where event in ("+marks+")",
                                      tuple(candidates)).fetchall()
                for (event_id,) in used:
                    candidates.pop(event_id,None)
                review_pool.update(candidates)
                if len(review_pool)>=count and len({r["reason_code"] for r in review_pool.values()})>=5:
                    break
        if not review_pool:
            raise HTTPException(503,"No unused evaluator shipments. Please try Judge.")
        if not expand:
            raw = b"review:" + secrets.token_bytes(32)
            owner = digest(key + raw.hex())
        # Choose underrepresented reasons first, even on an existing workspace.
        counts = Counter(r["reason"] for r in rows)
        groups = {}
        for uid, row in review_pool.items():
            groups.setdefault(row["reason_code"],deque()).append(uid)
        with lock:
            items = []
            while groups and len(items)<count:
                reason = min(groups, key=lambda r:counts[r])
                uid = groups[reason].popleft()
                if not groups[reason]:
                    del groups[reason]
                counts[reason] += 1
                c = new_case(review_pool[uid],key,"evaluation",tenant,uid)
                c.update(review_owner=owner, alias=secrets.token_urlsafe(16),
                         sandbox_demo=True, voice_match=False)
                items.append(c)
            marks = ",".join("?" for _ in items)
            blocked = {r[0] for r in db.execute(
                "select contact from blocked where contact in ("+marks+")",
                tuple(c["contact"] for c in items))}
            for c in items:
                open_case(c,c["contact"] in blocked)
            save_many(items)
            for c in items:
                review_pool.pop(c["event"])
        if not expand:
            response.set_cookie("relay_review",cipher.encrypt(raw).decode(),path="/api/review",
                                httponly=True,secure=os.getenv("COOKIE_SECURE")=="true",
                                samesite="strict",max_age=review_ttl)
        return review_rows(owner)


def owned_case(request, alias):
    for row in review_rows(review_owner(request)):
        if row["alias"] == alias:
            return load(row["id"])
    raise HTTPException(404,"Unknown shipment or session expired")


@review.get("/{role}/cases")
def review_dashboard(role: str, request: Request, response: Response):
    if role not in ("admin","operations","judge"):
        raise HTTPException(404)
    rows = [] if role=="judge" else assign_review(request,response)
    safe = [dict(row,id=row["alias"]) for row in rows]
    result = dashboard(safe,{"role":role,"email":"reviewer@example.invalid"},preview=True)
    if role=="admin":
        result["overview"].update(tms="Evaluator sandbox",voice_mode="off",
                                  feed={"status":"Loaded"})
    return result


@review.post("/operations/more")
def review_more(request: Request, response: Response):
    return {"total":len(assign_review(request,response,expand=True))}


@review.post("/judge/replay")
def review_judge(body: Replay):
    return replay(body,{"role":"judge"})


@review.get("/operations/cases/{alias}")
def review_detail(alias: str, request: Request):
    with lock:
        return case_view(dict(owned_case(request,alias),id=alias))


@review.post("/operations/cases/{alias}/{action}")
def review_manage(alias: str, action: str, body: Text, request: Request):
    if action not in ("take","release","reply","delivered","returned"):
        raise HTTPException(403,"Read-only outcome")
    with lock:
        c = owned_case(request,alias)
        if len(c["events"]) >= 120:
            raise HTTPException(409,"Conversation limit reached")
        desk_action(c,action,body)
        save(c)
        return {"state":c["state"]}


@review.get("/operations/chat/{alias}")
def review_chat(alias: str, request: Request):
    with lock:
        return chat_view(owned_case(request,alias))


@review.post("/operations/chat/{alias}/language")
def review_language(alias: str, body: LanguageChoice, request: Request):
    with lock:
        c = owned_case(request,alias)
        if c["state"] not in ("Waiting","Human") or len(c["events"])>=120:
            raise HTTPException(409,"Chat is no longer active")
        if set_language(c,body):
            save(c)
        return {"language":body.language}


@review.post("/operations/chat/{alias}")
def review_message(alias: str, body: CustomerText, request: Request):
    with lock:
        c = owned_case(request,alias)
        if len(c["events"])>=120 and not agent.is_stop(body.text):
            raise HTTPException(409,"Conversation limit reached")
        return dict(messages=deliver(c["id"],body.text,body.seen_messages))


app.include_router(review)
