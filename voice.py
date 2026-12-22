"""Opt-in outbound notification. Only the configured consenting phone can be dialled."""

import os, re, httpx
from xml.etree.ElementTree import Element, SubElement, tostring
from tms import digest

Hindi = "नमस्ते। आपकी डिलीवरी के लिए हमें आपका जवाब नहीं मिला। कृपया अपनी डिलीवरी चैट खोलकर समय या पता बताएं। आगे संदेश और कॉल रोकने के लिए चैट में स्टॉप, यानी एस टी ओ पी, लिखें। धन्यवाद।"
English = "Hello. We missed your delivery. Please open your delivery chat to choose a time or correct your address. Reply STOP in chat to opt out. Thank you."


def script(lang):
    if lang == "en":
        return ("en-IN", "Polly.Aditi", English)
    if lang == "ta":
        return (
            "ta-IN",
            "Google.ta-IN-Standard-C",
            "வணக்கம். உங்கள் பார்சலை வழங்க முடியவில்லை. நேரம் அல்லது முகவரியை உங்கள் டெலிவரி அரட்டையில் தெரிவிக்கவும். தொடர்பை நிறுத்த அரட்டையில் STOP என எழுதவும். நன்றி.",
        )
    return ("hi-IN", "Polly.Aditi", Hindi)


def xml(lang):
    locale, name, text = script(lang)
    root = Element("Response")
    SubElement(root, "Say", language=locale, voice=name).text = text
    SubElement(root, "Hangup")
    return tostring(root, encoding="unicode")


def mode():
    val = os.getenv("VOICE_MODE", "off")
    return val if val in ("simulate", "test", "customer") else "off"


def eligible(c):
    m = mode()
    if (
        m == "off"
        or c.get("source") != "desk"
        or c.get("sandbox_demo")
        or c.get("voice")
        or c.get("answered")
        or c.get("ack")
        or c.get("last") != "no_reply"
        or "reminded" not in c
        or c["state"] != "Human"
    ):
        return False
    if m == "simulate":
        return True
    if (
        os.getenv("VOICE_CONSENT") != "true"
        or not c.get("key")
        or c["key"] != os.getenv("TMS_API_KEY")
        or c["awb"] != os.getenv("VOICE_AWB")
    ):
        return False
    number = os.getenv("VOICE_TO", "")
    if not re.fullmatch(r"\+[1-9]\d{7,14}", number):
        return False
    if m == "customer":
        return c.get("voice_match") == digest(number)
    return True


def match(phone):
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        digits = "91" + digits
    return digest("+" + digits) if digits else None


def send(c):
    if mode() == "simulate":
        return "Simulated"
    if mode() not in ("test", "customer"):
        return "Disabled"
    sid = os.getenv("TWILIO_ACCOUNT_SID", "")
    token = os.getenv("TWILIO_AUTH_TOKEN", "")
    src = os.getenv("TWILIO_FROM", "")
    if not (
        re.fullmatch(r"AC[0-9a-fA-F]{32}", sid)
        and token
        and re.fullmatch(r"\+[1-9]\d{7,14}", src)
    ):
        return "Configuration missing"
    try:
        r = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
            auth=(sid, token),
            data={
                "To": os.environ["VOICE_TO"],
                "From": src,
                "Twiml": xml(c["lang"]),
                "Timeout": "20",
            },
            timeout=8,
            follow_redirects=False,
        )
        if r.status_code == 201 and r.json().get("sid"):
            return "Provider accepted"
        if 400 <= r.status_code < 500:
            return "Provider rejected"
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    return "Unverified"
