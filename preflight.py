"""Local staged/history checks. Optional anonymous checks never send TMS credentials."""

import argparse, re, subprocess, sys, json, urllib.request, urllib.parse
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args])


def check(condition, label):
    global failed
    print("PASS" if condition else "CHECK", label)
    if not condition:
        failed = True


failed = False
parser = argparse.ArgumentParser()
parser.add_argument("--repo", help="owner/repository")
parser.add_argument("--live", help="HTTPS origin")
parser.add_argument("--final", action="store_true")
args = parser.parse_args()
if not Path(".git").exists():
    sys.exit("Run from the Git repo root after git init and git add.")
secret = re.compile(
    rb"""(?im)(?:AIza[\w-]{32,}|AQ\.[\w-]{35,}|gh[pousr]_[\w]{30,}|github_pat_[\w]{40,}|AKIA[A-Z0-9]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-[\w-]{28,}|^\s*(?:export\s+)?(?:GEMINI_API_KEY|DATA_KEY|OPS_TOKEN|TMS_API_KEY|PASSWORD|SECRET_KEY|TWILIO_AUTH_TOKEN|TWILIO_ACCOUNT_SID|TWILIO_FROM|VOICE_TO)[ \t]*=[ \t]*["']?[a-zA-Z0-9_./+=-]{12,}(?![a-zA-Z0-9_./+=(-]))"""
)
badpath = re.compile(
    r"(?i)(?:^|/)(?:\.env(?!\.example$)(?:\..*)?|.*\.(?:db.*|sqlite.*|key|pem|pfx|log|zip)|pilot/.*|\.venv/.*|node_modules/.*)$"
)
seen = set()


def inspect(oid, name):
    if badpath.search(name):
        check(False, "Sensitive path " + name)
    if oid in seen:
        return
    seen.add(oid)
    if secret.search(git("cat-file", "blob", oid)):
        check(False, "Possible secret in " + name + " object " + oid[:10])


tracked = set()
for item in git("ls-files", "-s", "-z").split(b"\0"):
    if not item:
        continue
    meta, name = item.decode().split("\t", 1)
    tracked.add(name)
    inspect(meta.split()[1], name)
for commit in git("rev-list", "--all").decode().splitlines():
    if secret.search(git("show", "-s", "--format=%B", commit)):
        check(False, "Commit message " + commit[:10])
    for item in git("ls-tree", "-rz", commit).split(b"\0"):
        if not item:
            continue
        meta, name = item.decode().split("\t", 1)
        if meta.split()[1] == "blob":
            inspect(meta.split()[2], name)
print("Scanned", len(seen), "unique files/versions. Pattern checks can miss secrets.")
for file in [
    "README.md",
    "ARCHITECTURE.md",
    ".env.example",
    "docs/discovery.md",
    "main.py",
    "voice.py",
    "static/app.js",
    "requirements.txt",
    "Dockerfile",
]:
    check(file in tracked, "Tracked " + file)
days = sorted(set(git("log", "--all", "--format=%as").decode().split()))
print("Local author dates across refs:", ", ".join(days) or "no commits")
if args.final:
    check(
        len(days) >= 5,
        "At least five distinct local dates. Confirm actual pilot window on GitHub.",
    )
    check(not git("status", "--porcelain"), "Clean local tree")
    check(bool(args.repo and args.live), "Both --repo and --live supplied")


def get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


if args.repo:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo):
        sys.exit("Use owner/repository")
    try:
        base = "https://api.github.com/repos/" + args.repo
        repo = get(base)
        check(
            repo["private"] is False, "Public GitHub repo created " + repo["created_at"]
        )
        head = get(
            base + "/commits/" + urllib.parse.quote(repo["default_branch"], safe="")
        )
        check(
            head["sha"] == git("rev-parse", "HEAD").decode().strip(),
            "Public default branch matches local HEAD",
        )
    except Exception as exc:
        check(False, "GitHub lookup " + type(exc).__name__)
if args.live:
    url = args.live.rstrip("/")
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?", url):
        sys.exit("Use a public HTTPS origin")
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            check(b"static/app.js" in r.read(), "Anonymous UI shell")
        check(get(url + "/health")["mode"] == "remote", "Official mode")
        paths = get(url + "/openapi.json")["paths"]
        for route in [
            "/api/eval/conversations",
            "/api/eval/conversations/{id}/messages",
        ]:
            check("post" in paths.get(route, {}), "POST " + route)
    except Exception as exc:
        check(False, "Live lookup " + type(exc).__name__)
sys.exit(int(failed))
