import time, os, json, sqlite3, threading, secrets, re, statistics
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Depends, Request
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
db = sqlite3.connect(os.getenv("DB", "desk.db"), check_same_thread=False)
db.executescript("""
CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, event TEXT UNIQUE, contact TEXT, content BLOB);
CREATE TABLE IF NOT EXISTS blocked(contact TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS receipts(op TEXT PRIMARY KEY, payload BLOB);
""")
if "lookup" not in [row[1] for row in db.execute("pragma table_info(cases)")]:
    db.execute("ALTER TABLE cases ADD COLUMN lookup TEXT")
db.execute("CREATE INDEX IF NOT EXISTS cases_lookup ON cases(lookup)")
key = os.getenv("DATA_KEY")
if not key:
    file = Path("desk.key")
    if not file.exists():
        file.write_bytes(Fernet.generate_key())
        file.chmod(0o600)
    key = file.read_bytes()
cipher = Fernet(key)
demo = os.getenv("DEMO", "true") == "true"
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


# One process owns this SQLite DB. Keep only the queue projection in memory.
# Never cache conversations, contact data, addresses or TMS credentials here.
_queue = None


def projection(c):
    row = {k: c[k] for k in (
        "id", "awb", "brand", "state", "reason", "lang", "created",
        "ended", "final", "answered", "voice", "source"
    ) if k in c}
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


def save(c):
    db.execute(
        "insert into cases(id,event,contact,content,lookup) values(?,?,?,?,?) on conflict(id) do update set content=excluded.content",
        (
            c["id"],
            c["event"],
            c["contact"],
            encrypt(c),
            digest(digest(c["key"]) + c["awb"]),
        ),
    )
    db.commit()
    if _queue is not None:
        _queue[c["id"]] = projection(c)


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
        event(c, "NDR received")
        if db.execute("select 1 from blocked where contact=?", (contact,)).fetchone():
            c["state"] = "Opted out"
        else:
            add(c, agent.opening(c))
        save(c)
        return c


def commit(c):
    w = c["write"]
    a = w["action"]
    op = digest(c["event"] + json.dumps(w, sort_keys=True))
    stop = a == "opt_out"
    if stop:
        db.execute("insert or ignore into blocked values(?)", (c["contact"],))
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
            add(c, agent.say(c, "ops"))
    else:
        db.execute("insert or ignore into receipts values(?,?)", (op, encrypt(w)))
        c["outcome"] = c.pop("write")
        c["state"] = "Opted out" if stop else "Resolved"
        c["ended"] = time.time()
        event(
            c,
            ("Sandbox" if c["key"] and not demo else "Simulator") + " accepted · " + a,
        )
        if not stop:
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
        if c.get("write"):
            commit(c)
        else:
            add(c, reply)
            if c.get("pending"):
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
            not voice.eligible(c)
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
        due = []
        with lock:
            for row in db.execute("select content from cases").fetchall():
                c = decode(row)
                if tick(c, time.time()):
                    save(c)
                    if voice.eligible(c):
                        due.append(c["id"])
        for case_id in due:
            if stop.is_set():
                return
            voice_fallback(case_id)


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
                for row in rows:
                    start(row, key)
                if stop.wait(2.6):
                    return
            feed_status.update(status="Synced")
        except (Failure, ValueError, KeyError, TypeError):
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
        pending=None if c.get("write") else c.get("pending"),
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
    durations = [
        c["ended"] - c["created"]
        for c in cs
        if c.get("ended") and c["state"] == "Resolved"
    ]
    cost = None if user["role"] == "judge" else os.getenv("PILOT_COST_INR")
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
    c["unclaimed"] = unclaimed(c)
    c["proposal"] = (c.get("pending") or {}).get("action") if c["state"] == "Waiting" else None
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
        if action == "take" and c["state"] == "Waiting":
            c["state"] = "Human"
            c.pop("pending", None)
            c.pop("draft", None)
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
        elif action == "retry" and c["state"] in ["Review", "Syncing"]:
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
            event(c, "Desk verified courier result · " + action)
        else:
            raise HTTPException(409, "Action unavailable")
        save(c)
        return {"state": c["state"]}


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
            save(c)
        return {"language": lang}


@app.get("/api/chat/{id}")
def chat(id: str):
    with lock:
        c = load(id)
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
