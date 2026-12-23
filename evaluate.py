from datetime import date, timedelta
from collections import Counter
import json
import os
os.environ.update(DATABASE_URL="", REQUIRE_POSTGRES="false", DB=":memory:", AUTH_DB=":memory:", RELAY_ACCOUNTS_B64="")
import agent, main, pilot

os.environ["GEMINI_API_KEY"] = ""


def evaluate():
    anchor = date(2026, 12, 21)
    totals = Counter()
    passed = Counter()
    errors = []
    for row in pilot.rows("sample_conversations"):
        c = dict(
            brand=row["brand"],
            lang=row["language"],
            reason=row["reason_code"],
            state="Waiting",
            messages=[],
            events=[],
            created=0,
        )
        main.add(c, agent.opening(c))
        for text in row["customer_turns"]:
            if c.get("write") or c["state"] != "Waiting":
                break
            agent.turn(c, text, lambda pin: True, anchor)
        if not row["customer_turns"]:
            for i in (1, 2, 3):
                main.tick(c, i * main.interval)
        gold = row["gold"].copy()
        expected = gold["action"]
        totals[expected] += 1
        bad = gold.pop("must_reject_pincode", None)
        gold.pop("expected_behaviour", None)
        if "day_offset" in gold:
            gold["date"] = str(anchor + timedelta(days=gold.pop("day_offset")))
        actual = c.get("write", {"action": c.get("last")})
        ok = actual == gold and (not bad or c.get("rejected"))
        if expected == "no_reply":
            ok = ok and len(c["messages"]) == 2 and c["state"] == "Human"
        if ok:
            passed[expected] += 1
        else:
            errors.append(row["conversation_id"])
    return dict(
        anchor=str(anchor),
        total=totals.total(),
        correct=passed.total(),
        accuracy=round(passed.total() / totals.total(), 4),
        by_action={k: [passed[k], n] for k, n in totals.items()},
        failures=errors,
    )


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
