"""Optional Gemini classifier. Only closed-vocabulary features can leave this process."""

import os, httpx, re

vocabulary = set(
    """change update move another place wrong address new correct misplaced building need modify delivery
later tomorrow different time schedule again attempt retry please pay cash card payment digital money
available unable accept receive parcel send back reject cancel return not no anymore want do never
mera mujhe nahi kar do nahi abhi baad mein lena bhejo ghar badal paisa kal aaj चाहिए नहीं भुगतान समय पता वापस
நேரம் முகவரி பணம் வேண்டாம் மாற்றவும்""".split()
)
labels = ("address_update", "reattempt", "rto", "prepaid", "ops", "redirect")


def features(text):
    return " ".join(
        word for word in re.split(r"[\s.,!?;:/]+", text.lower()) if word in vocabulary
    )[:256]


def infer(text):
    key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL")
    safe = features(text)
    if not (key and model and safe and re.fullmatch("[a-zA-Z0-9._-]+", model)):
        return "redirect"
    prompt = (
        "Classify delivery intent from keywords in order. Ambiguous or negated requests must be redirect. Return exactly one label from "
        + ", ".join(labels)
        + ". Keywords: "
        + safe
    )
    import time

    for attempt in range(2):
        try:
            response = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0},
                },
                timeout=10,
            )
            response.raise_for_status()
            parts = response.json()["candidates"][0]["content"]["parts"]
            label = (
                "".join(p.get("text", "") for p in parts if not p.get("thought"))
                .strip()
                .lower()
            )
            if label in labels:
                print("Gemini classified:", label, flush=True)
                return label
            print("Gemini: unexpected label")
            break
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            print("Gemini HTTP", code)
            if code not in (500, 502, 503, 504):
                break
        except httpx.RequestError as exc:
            print("Gemini:", type(exc).__name__)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            print("Gemini: unexpected response format")
            break
        if attempt == 0:
            time.sleep(1)
    return "redirect"
