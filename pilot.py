"""Download verified public fixtures. Never commit customer data."""

import hashlib, io, json, zipfile, sys, urllib.request
from pathlib import Path

root = Path("pilot")


def fetch():
    url = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797841775583-dellivery_pack_v1.1.zip"
    data = (
        Path(sys.argv[2]).read_bytes()
        if len(sys.argv) > 2
        else urllib.request.urlopen(url, timeout=60).read()
    )
    assert (
        hashlib.sha256(data).hexdigest()
        == "29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb"
    )
    root.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for f in [
            "ndr_events.jsonl",
            "sample_conversations.jsonl",
            "kickoff_transcript.md",
            "client_brief.md",
        ]:
            (root / f).write_bytes(z.read(f))


def rows(name):
    with (root / (name + ".jsonl")).open(encoding="utf8") as f:
        yield from map(json.loads, f)


if __name__ == "__main__":
    if sys.argv[1] == "fetch":
        fetch()
    elif sys.argv[1] == "import":
        import main

        if not main.demo:
            raise SystemExit("Use a local demo database")
        for row in rows("ndr_events"):
            main.start(row)
        print("Pilot import complete")
