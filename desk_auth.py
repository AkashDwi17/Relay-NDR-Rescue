"""Server-side sessions for Relay. Accounts are provisioned from the host console."""

import argparse, base64, json, sys
from collections import defaultdict, deque
import getpass, hashlib, os, re, secrets, sqlite3, threading, time
from pathlib import Path
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from dotenv import load_dotenv

load_dotenv()
router = APIRouter(prefix="/api/auth")
# Hosted credentials live in Render's secret store. Keep the account snapshot
# isolated from local accounts and discard sessions on process restart.
snapshot = os.getenv("RELAY_ACCOUNTS_B64", "").strip() if __name__ != "__main__" else ""
store = sqlite3.connect(
    ":memory:" if snapshot else (os.getenv("AUTH_DB") or str(Path(__file__).with_name("accounts.db"))),
    check_same_thread=False,
    timeout=10,
)
store.executescript("""
CREATE TABLE IF NOT EXISTS accounts(email TEXT PRIMARY KEY, password TEXT NOT NULL, role TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, email TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS session_owner ON sessions(email);
""")
lock = threading.RLock()
passwords = PasswordHasher()
dummy = passwords.hash(secrets.token_hex(24))
attempts = defaultdict(deque)
cookie = "relay_session"
roles = ("admin", "operations", "judge")


def read_snapshot(value):
    try:
        rows = json.loads(base64.b64decode(value, validate=True))
        if not isinstance(rows, list) or not 1 <= len(rows) <= 3:
            raise ValueError
        emails, assigned = set(), set()
        for row in rows:
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError
            email, phc, role = row
            if (role not in roles or role in assigned or email in emails
                or len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
                or not phc.startswith("$argon2id$")):
                raise ValueError
            passwords.check_needs_rehash(phc)
            emails.add(email)
            assigned.add(role)
        return rows
    except (ValueError, TypeError, AttributeError, RecursionError):
        raise ValueError("Invalid RELAY_ACCOUNTS_B64. Re-export the login snapshot.") from None


if snapshot:
    with store:
        store.executemany("INSERT INTO accounts VALUES (?,?,?)", read_snapshot(snapshot))
    print("Relay cloud login enabled for roles:", ", ".join(
        r[0] for r in store.execute("SELECT role FROM accounts ORDER BY role")
    ), flush=True)


def export_snapshot():
    if sys.stdout.isatty():
        raise SystemExit("Use the export command with | Set-Clipboard. Keep the value private.")
    rows = store.execute("SELECT email,password,role FROM accounts ORDER BY role").fetchall()
    if not rows:
        raise SystemExit("No local accounts. Create an account with desk_auth.py create judge first.")
    if len({r[2] for r in rows}) != len(rows):
        raise SystemExit("More than one account per role. Use a separate AUTH_DB for the pilot accounts.")
    value = base64.b64encode(json.dumps(rows).encode()).decode()
    read_snapshot(value)
    print("Exported roles: " + ", ".join(r[2] for r in rows), file=sys.stderr)
    print(value)


def provision(email, role, password, reset=False):
    email = email.strip().lower()
    if (
        role not in roles
        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
        or len(email) > 254
    ):
        raise ValueError("Enter a valid email address and role.")
    if not 15 <= len(password) <= 256:
        raise ValueError("Use a password of 15 to 256 characters.")
    with lock, store:
        exists = store.execute(
            "SELECT 1 FROM accounts WHERE email=?", (email,)
        ).fetchone()
        if bool(exists) != reset:
            raise ValueError(
                "Account already exists. Use reset."
                if exists
                else "Unknown account. Use create."
            )
        store.execute(
            "INSERT OR REPLACE INTO accounts VALUES (?,?,?)",
            (email, passwords.hash(password), role),
        )
        store.execute("DELETE FROM sessions WHERE email=?", (email,))


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def protect(req):
    if req.headers.get("x-relay") != "desk" or req.headers.get(
        "sec-fetch-site", "same-origin"
    ) not in ("same-origin", "none"):
        raise HTTPException(403, "Use the desk app")


def identity(request: Request):
    token = fingerprint(request.cookies.get(cookie, ""))
    with lock:
        row = store.execute(
            "SELECT email,role FROM sessions JOIN accounts USING(email) WHERE token=? AND expires>?",
            (token, time.time()),
        ).fetchone()
    if not row:
        raise HTTPException(401, "Sign in")
    if request.method == "POST":
        protect(request)
    return {"email": row[0], "role": row[1]}


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: SecretStr = Field(max_length=256)
    remember: bool = False
    role: str = Field(pattern="^(admin|operations|judge)$")


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    protect(request)
    email = body.email.strip().lower()
    ip = request.client.host if request.client else "unknown"
    with lock, store:
        now = time.time()
        log = attempts[ip]
        while log and log[0] <= now - 300:
            log.popleft()
        if len(log) >= 8:
            raise HTTPException(429, "Too many attempts. Try again in five minutes.")
        row = store.execute(
            "SELECT password, role FROM accounts WHERE email=?", (email,)
        ).fetchone()
        try:
            ok = passwords.verify(
                row[0] if row else dummy, body.password.get_secret_value()
            )
        except VerificationError:
            ok = False
        if not (ok and row and row[1] == body.role):
            log.append(now)
            raise HTTPException(401, "Check the selected role, email and password")
        log.clear()
        token = secrets.token_urlsafe(32)
        ttl = 7 * 86400 if body.remember else 86400
        store.execute(
            "DELETE FROM sessions WHERE expires<=? OR token=?",
            (now, fingerprint(request.cookies.get(cookie, ""))),
        )
        store.execute(
            "INSERT INTO sessions VALUES (?,?,?)",
            (fingerprint(token), email, int(now) + ttl),
        )
        secure = (
            request.url.scheme == "https"
            or os.getenv("COOKIE_SECURE") == "true"
            or request.url.hostname not in ("127.0.0.1", "localhost", "::1")
        )
        response.set_cookie(
            cookie,
            token,
            httponly=True,
            secure=secure,
            samesite="strict",
            max_age=ttl if body.remember else None,
            path="/api",
        )
        return {"email": email, "role": row[1]}


@router.post("/logout")
def logout(request: Request, response: Response):
    protect(request)
    with lock, store:
        store.execute(
            "DELETE FROM sessions WHERE token=?",
            (fingerprint(request.cookies.get(cookie, "")),),
        )
    response.delete_cookie(cookie, path="/api")
    return {"ok": True}


def cli():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("create", "reset", "remove"))
    parser.add_argument("role", choices=roles)
    args = parser.parse_args()
    email = input("Account email: ").strip().lower()
    if args.command == "remove":
        with store:
            if not store.execute(
                "DELETE FROM accounts WHERE email=? AND role=?", (email, args.role)
            ).rowcount:
                raise SystemExit("Account or role not found.")
            store.execute("DELETE FROM sessions WHERE email=?", (email,))
        print("Account removed and sessions revoked.")
        return
    pw = getpass.getpass("Password (15+ characters, hidden): ")
    if pw != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords do not match.")
    try:
        provision(email, args.role, pw, args.command == "reset")
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("Account saved. Sign in with the email and password.")


if __name__ == "__main__":
    if sys.argv[1:] == ["export"]:
        export_snapshot()
    else:
        cli()
