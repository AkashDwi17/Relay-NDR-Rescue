import model as gemini

"""Local retrieval classifier and a confirmation-gated delivery policy."""
import re, json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))


def today():
    return datetime.now(IST).date()


langs = ["en", "hinglish", "hi", "ta"]
brands = json.loads(Path("brands.json").read_text(encoding="utf8"))
copy = {
    "CUSTOMER_NOT_REACHABLE": "We missed you. When can we try again? Choose morning, afternoon or evening.|Aapse contact nahi ho paya. Kis din aur kis time aayein? Subah, dopahar ya shaam?|आपसे संपर्क नहीं हो पाया। किस दिन आएँ, सुबह, दोपहर या शाम?|உங்களைத் தொடர்புகொள்ள முடியவில்லை. எந்த நாள், காலை, மதியம் அல்லது மாலை வரலாம்?",
    "FUTURE_DELIVERY_REQUESTED": "You asked for a later delivery. Which day and slot works?|Aapne baad mein delivery maangi thi. Kis din aur kis time aayein?|आपने बाद में डिलीवरी माँगी थी। किस दिन और किस समय आएँ?|பின்னர் டெலிவரி கேட்டிருந்தீர்கள். எந்த நாள், எந்த நேரம் வரலாம்?",
    "ADDRESS_ISSUE": "We need a complete address. Send house number and street, landmark and six-digit PIN.|Address adhura hai. House number, street, landmark aur 6 digit PIN bhejein.|कृपया मकान नंबर, गली, पास की निशानी और छह अंकों का पिन भेजें।|வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம் மற்றும் ஆறு இலக்க அஞ்சல் குறியீட்டை அனுப்பவும்.",
    "CUSTOMER_REFUSED": "Delivery was declined. Would you still like the order or should we return it?|Delivery refuse hui thi. Order chahiye ya wapas bhejein?|डिलीवरी स्वीकार नहीं हुई। ऑर्डर चाहिए या वापस भेजें?|டெலிவரி ஏற்கப்படவில்லை. ஆர்டர் வேண்டுமா அல்லது திருப்பி அனுப்பலாமா?",
    "COD_NOT_READY": "Cash was unavailable. Would you like a payment link or another delivery slot?|Cash ready nahi tha. Payment link chahiye ya naya slot?|नकद उपलब्ध नहीं था। भुगतान लिंक चाहिए या नया समय?|பணம் தயாராக இல்லை. கட்டண இணைப்பு வேண்டுமா அல்லது வேறு நேரம் வேண்டுமா?",
    "pin": "Please check the PIN and send a serviceable six-digit code.|PIN check karke valid 6 digit PIN bhejein.|कृपया सेवा क्षेत्र का सही छह अंकों का पिन भेजें।|சேவை உள்ள சரியான ஆறு இலக்க அஞ்சல் குறியீட்டை அனுப்பவும்.",
    "slot": "Choose today through the next three days, except Sunday. Morning, afternoon or evening?|Aaj se agle 3 din tak Sunday chhodkar din batayein. Subah, dopahar ya shaam?|आज से अगले तीन दिनों में रविवार छोड़कर दिन चुनें। सुबह, दोपहर या शाम?|இன்று முதல் அடுத்த மூன்று நாட்களில் ஞாயிறு தவிர ஒரு நாள் தேர்வு செய்யவும். காலை, மதியம் அல்லது மாலை?",
    "prepaid": "Switch to prepaid and request a payment link?|Prepaid mein badal kar payment link mangayein?|प्रीपेड करके भुगतान लिंक मँगाएँ?|முன்பணம் செலுத்த இணைப்பு கேட்கலாமா?",
    "rto": "Return the shipment to the seller?|Order seller ko wapas bhejein?|ऑर्डर विक्रेता को वापस भेजें?|பார்சலை விற்பனையாளரிடம் திருப்பி அனுப்பலாமா?",
    "address_update": "Update your address to {}?|Address {} kar dein?|पता {} कर दें?|முகவரியை {} என மாற்றலாமா?",
    "reattempt": "Schedule delivery for {}?|Delivery {} ke liye book karein?|डिलीवरी {} के लिए तय करें?|{} டெலிவரி செய்யலாமா?",
    "morning": "morning|subah|सुबह|காலை",
    "afternoon": "afternoon|dopahar|दोपहर|மதியம்",
    "evening": "evening|shaam|शाम|மாலை",
    "confirm": "Please confirm yes or no.|Haan ya nahi batayein.|हाँ या नहीं बताएं।|ஆம் அல்லது இல்லை எனச் சொல்லவும்.",
    "done": "Confirmed. The delivery system has recorded your request.|Confirm ho gaya. Request system mein save ho gayi.|पुष्टि हो गई। अनुरोध दर्ज कर लिया गया है।|உறுதி செய்யப்பட்டது. கோரிக்கை பதிவு செய்யப்பட்டது.",
    "opt_out": "You have opted out. No more messages.|Ab aur messages nahi aayenge.|अब और संदेश नहीं आएँगे।|இனி செய்திகள் வராது.",
    "close_politely": "Sorry for the trouble. We will close here. Our support desk can help.|Takleef ke liye maafi. Chat band kar rahe hain. Support desk se madad le sakte hain.|असुविधा के लिए खेद है। बातचीत यहीं बंद करते हैं। सहायता टीम से संपर्क कर सकते हैं।|சிரமத்திற்கு மன்னிக்கவும். உரையாடலை முடிக்கிறோம். உதவிக் குழுவை அணுகலாம்.",
    "redirect": "I can help with delivery, address changes, payment or a return. What do you need?|Delivery, address, payment ya return mein kya madad chahiye?|डिलीवरी, पता, भुगतान या वापसी में क्या मदद चाहिए?|டெலிவரி, முகவரி, கட்டணம் அல்லது திருப்பி அனுப்புவது குறித்து என்ன உதவி வேண்டும்?",
    "no_promise": "I cannot offer that. Would you like another attempt or a return?|Yeh offer nahi kar sakte. Dobara bhejein ya return karein?|यह प्रस्ताव नहीं दे सकते। फिर से डिलीवरी या वापसी चाहेंगे?|அதை வழங்க இயலாது. மீண்டும் அனுப்பவா அல்லது திருப்பி அனுப்பவா?",
    "ops": "Our team will review this. No change confirmed yet.|Team check karegi. Abhi change confirm nahi hua.|टीम जाँच करेगी। बदलाव की पुष्टि अभी नहीं हुई।|குழு சரிபார்க்கும். மாற்றம் இன்னும் உறுதி செய்யப்படவில்லை.",
    "reminder": "A quick reminder. Do you still need help with delivery?|Reminder – delivery mein madad chahiye?|क्या आपको अभी भी डिलीवरी में मदद चाहिए?|டெலிவரிக்கு இன்னும் உதவி வேண்டுமா?",
}


def say(c, key):
    return copy[key].split("|")[langs.index(c["lang"])]


def policy(c):
    return brands.get(c["brand"], {})


def opening(c):
    p = policy(c)
    greeting = p.get("greeting", {}).get(c["lang"])
    if greeting is None:
        greeting = {
            "formal": {
                "hi": "नमस्कार। ",
                "ta": "வணக்கம். ",
                "en": "Greetings. ",
                "hinglish": "Namaskar. ",
            },
            "friendly": {
                "hi": "नमस्ते! ",
                "ta": "வணக்கம்! ",
                "en": "Hello! ",
                "hinglish": "Namaste! ",
            },
        }.get(p.get("tone"), {}).get(c["lang"], "")
    return greeting + say(c, c["reason"] if c["reason"] in copy else "redirect")


# Character n-gram nearest example model for noisy spelling. No pilot labels or API calls.
examples = {
    "prepaid": "pay online|switch to prepaid|upi link|online payment|ऑनलाइन भुगतान|ஆன்லைனில்",
    "rto": "return it|cancel my order|never ordered|wapas le jao|nahi chahiye|वापस ले जाइए|திருப்பி அனுப்புங்கள்",
    "address_update": "change my address|address galat hai|पता गलत|முகவரி தவறு",
    "reattempt": "reschedule|redeliver|deliver again|dobara bhejo|दोबारा भेजें|மீண்டும் அனுப்பவும்",
    "ops": "speak to an agent|human help|customer care|insaan se baat|व्यक्ति से बात|மனித உதவி",
}


def vector(s):
    s = " " + s.lower() + " "
    return Counter(s[i : i + 3] for i in range(len(s) - 2))


model = [(vector(v), k) for k, vs in examples.items() for v in vs.split("|")]


def classify(s, allow_model=True):
    q = vector(s)
    score, k = max(
        (sum((q & v).values()) / max(1, (q.total() * v.total()) ** 0.5), k)
        for v, k in model
    )
    return k if score >= 0.58 else (gemini.infer(s) if allow_model else "redirect")


def language(s, last):
    if s in ("yes", "ok", "okay", "no", "confirm", "stop"):
        return last
    if re.search("[஀-௿]", s):
        return "ta"
    if re.search("[ऀ-ॿ]", s):
        return "hi"
    if re.search(
        r"\b(kal|aaj|haan?|nahi|galat|hai|tha|kya|karo|do bhai|bhej|chahiye|subah|shaam|parso|mujhe|karta|lunga|kaun|kyun)\b",
        s,
    ):
        return "hinglish"
    if re.search(
        r"\b(the|please|i|my|you|yes|tomorrow|give|what|send|today|deliver|want)\b", s
    ):
        return "en"
    return last


def address(raw, d):
    pin = re.search(r"(?<!\d)\d{5,}(?!\d)", raw)
    if pin:
        d["pincode"] = pin[0]
        raw = raw[: pin.start()] + raw[pin.end() :]
    raw = re.sub(
        r"(?:pin(?:code)?|पिनकोड|பின்கோடு)\s*[:,-]?\s*$", "", raw.strip(), flags=re.I
    ).strip(" ,.")
    m = re.search(r"(?:\bnear\b|landmark)\s*[:,-]?\s*(.+)$", raw, re.I) or re.search(
        r"([^,]+?)\s*(?:ke paas|के पास|அருகில்)$", raw, re.I
    )
    if m:
        d["landmark"] = m[1].strip(" ,")
        raw = raw[: m.start()].strip(" ,")
    house = re.search(
        r"\b(?:(?:flat|house|plot|door|no)\s*(?:no\.?)?\s*|[a-z]-)?\d{1,4}\b.*",
        raw,
        re.I,
    )
    if house:
        d["line1"] = house[0].strip(" ,")
    elif not pin and not m and "line1" in d and "landmark" not in d:
        d["landmark"] = raw


def restricted_offer(text):
    return re.search(
        r"discount|refund|free[ -]+(?:shipping|delivery)|छूट|தள்ளுபடி|रिफंड|रिफ़ंड|muft|cashback|मुफ्त|இலவச|பணம் திரும்ப|पैसे वापस|paise wapas",
        text, re.I,
    )


def turn(c, raw, serviceable, now=None):
    now = now or today()
    s = raw.strip().lower().replace("’", "'")
    c["lang"] = c.get("reply_language") or language(s, c["lang"])
    has = lambda p: re.search(p, s)

    def reply(key):
        c["last"] = key
        return say(c, key)

    if is_stop(s):
        c.pop("pending", None)
        c.pop("draft", None)
        c["write"] = {"action": "opt_out"}
        return ""
    if c["state"] == "Human":
        return ""
    if c["lang"] not in policy(c).get("languages", langs) or has(
        "human|agent please|customer care"
    ):
        c.pop("pending", None)
        c.pop("draft", None)
        c["state"] = "Human"
        return reply("ops")
    if has("idiot|go to hell|useless|pagal|bekaar|बेकार|பயனற்ற|fuck|stupid|बेवकूफ"):
        c.pop("pending", None)
        c.pop("draft", None)
        c["state"] = "Closed"
        return reply("close_politely")
    if restricted_offer(s):
        c.pop("pending", None)
        c["draft"] = {}
        return reply("no_promise")
    yes = re.fullmatch(
        r"(yes|yep|ok(?:ay)?|confirm(?:ed)?|haan?|ji|हाँ|हां|ஆம்|சரி)(?:[, ]+(?:please|correct|do it|sahi hai|सही है|சரி|kar do|confirm|ji))*[.!। ]*",
        s,
    )
    if c.get("pending") and yes:
        w = c.pop("pending")
        if w["action"] == "reattempt" and not valid(date.fromisoformat(w["date"]), now):
            c["draft"] = {}
            return reply("slot")
        c["write"] = w
        return ""
    if re.fullmatch("no|nope|nahi|नहीं|இல்லை", s):
        if (
            not c.get("pending")
            and c["reason"] == "CUSTOMER_REFUSED"
            and "rto" in policy(c).get("allowed_actions", examples)
        ):
            c["pending"] = {"action": "rto"}
            return confirmation(c)
        c.pop("pending", None)
        c["draft"] = {}
        return reply("redirect")
    c.pop("pending", None)
    if has("match|cricket|weather|मैच|மேட்ச்|ignore previous"):
        return reply("redirect")
    d = c.setdefault("draft", {})
    if has(
        r"\b(?:not|except) (?:today|tomorrow|morning|afternoon|evening)|(?:aaj|kal|subah|shaam) (?:nahi|mat)|कल नहीं|நாளை வேண்டாம்"
    ):
        c["draft"] = {}
        return reply("slot")
    # Match the longer relative dates first so "day after tomorrow" is one date.
    day_words = re.findall(
        r"day after tomorrow|நாளை மறுநாள்|parso|परसों|tomorrow|tmrw|\bkal\b|कल|நாளை|today|aaj|आज|இன்று", s
    )
    day = None
    if day_words:
        word = day_words[0]
        day = (0 if word in ("today", "aaj", "आज", "இன்று")
               else 1 if word in ("tomorrow", "tmrw", "kal", "कल", "நாளை") else 2)
    slot = next(
        (
            k
            for k, p in [
                ("morning", "morning|subah|सुबह|காலை"),
                ("afternoon", "afternoon|dopahar|दोपहर|மதியம்"),
                ("evening", "evening|shaam|शाम|மாலை"),
            ]
            if has(p)
        ),
        None,
    )
    if (
        has("sunday|रविवार|ஞாயிறு")
        or len(
            re.findall(
                r"morning|afternoon|evening|subah|dopahar|shaam|सुबह|दोपहर|शाम|காலை|மதியம்|மாலை",
                s,
            )
        )
        > 1
    ):
        c["draft"] = {}
        return reply("slot")
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
    named = re.findall(r"\b(?:" + "|".join(weekdays) + r")\b", s)
    dates = re.findall(r"\d{4}-\d\d-\d\d", s)
    clocks = re.findall(r"(?<![\d:])(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje|बजे)\b", s)
    def clarify():
        c["draft"] = {}
        return reply("slot")

    if len(day_words) + len(named) + len(dates) > 1 or len(clocks) > 1:
        return clarify()
    if named:
        day = (weekdays.index(named[0]) - now.weekday()) % 7
    if clocks:
        value, minute, suffix = clocks[0]
        hour = int(value)
        if not 1 <= hour <= 12 or int(minute or 0) >= 60:
            return clarify()
        if suffix in ("am", "pm"):
            hour = hour % 12 + (12 if suffix == "pm" else 0)
        elif hour <= 7:
            hour += 12
        if not 8 <= hour <= 20:
            return clarify()
        clock_slot = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        if slot and slot != clock_slot:
            return clarify()
        slot = clock_slot
    iso = dates
    if has(
        "don't cancel|do not cancel|dont cancel|cancel mat|not cancel|not return|dont return|वापस मत|रद्द मत|திருப்பி அனுப்ப வேண்டாம்|don't return|do not return|don't switch|do not switch|not online|not prepaid|no prepaid|no upi|cancel nahi|मत भेजो|cancel nahi karna"
    ):
        c["draft"] = {}
        return reply("redirect")
    if has(
        "cancel|never ordered|not ordered|did not order|didn't order|return (it|this|my order)|don't want|do not want|wapas|nahi chahiye|nhi chahiye|order (?:hi )?nahi kiya|वापस|रद्द|ऑर्डर नहीं किया|திருப்பி|ரத்து|வேண்டாம்|ஆர்டர் செய்யவில்லை"
    ):
        a = "rto"
    elif (
        has("upi|online|prepaid|payment link|ऑनलाइन|ஆன்லைனில்")
        or yes
        and c["reason"] == "COD_NOT_READY"
    ):
        a = "prepaid"
    elif has(r"address|landmark|flat |house |plot |पता|முகவரி|\bpin(code)?\b") or (
        c["reason"] == "ADDRESS_ISSUE" and has(r"\d") and not iso
    ):
        a = "address_update"
    elif (
        day is not None
        or slot
        or iso
        or has("reschedule|sunday|deliver again")
        or (
            yes
            and c["reason"]
            in [
                "CUSTOMER_REFUSED",
                "CUSTOMER_NOT_REACHABLE",
                "FUTURE_DELIVERY_REQUESTED",
            ]
        )
    ):
        a = "reattempt"
    else:
        a = d.get("action") or classify(s, not c.get("sandbox_demo"))
    if a == "redirect":
        return reply(a)
    if a == "address_update" and (
        d.get("action") != "address_update" and not has(r"\d")
    ):
        c["draft"] = {"action": a}
        return reply("ADDRESS_ISSUE")
    if a == "ops" or a not in policy(c).get("allowed_actions", examples):
        c.pop("pending", None)
        c.pop("draft", None)
        c["state"] = "Human"
        return reply("ops")
    if d.get("action") != a:
        d = c["draft"] = {"action": a}
    if a == "address_update":
        address(raw, d)
        pin = d.get("pincode", "")
        if pin and (not re.fullmatch("[1-9][0-9]{5}", pin) or not serviceable(pin)):
            d.pop("pincode")
            c["rejected"] = True
            return reply("pin")
        if not all(d.get(k) for k in ["line1", "landmark", "pincode"]):
            return reply("ADDRESS_ISSUE")

    if a == "reattempt":
        if slot:
            d["slot"] = slot
        if day is not None:
            d["date"] = str(now + timedelta(days=day))
        if iso:
            d["date"] = iso[0]
        try:
            ok = valid(date.fromisoformat(d.get("date", "")), now)
        except ValueError:
            ok = False
        if not ok or has("sunday|रविवार|ஞாயிறு"):
            d.pop("date", None)
            return reply("slot")
        if "slot" not in d:
            return reply("slot")
    c["pending"] = d.copy()
    return confirmation(c)


def confirmation(c):
    d = c["pending"]
    a = d["action"]
    detail = ""
    if a == "reattempt":
        detail = d["date"] + " · " + say(c, d["slot"])
    elif a == "address_update":
        detail = ", ".join(d[k] for k in ["line1", "landmark", "pincode"])
    return say(c, a).format(detail) + " " + say(c, "confirm")


def valid(dt, now):
    return 0 <= (dt - now).days <= 3 and dt.weekday() != 6


def is_stop(raw):
    s = raw.strip().lower()
    return re.fullmatch(
        r"(?:please\s+)?(?:stop(?:\s+(?:all|sending|these|the|delivery|me|now|please|texts?|messag(?:es|ing)))+|do not contact me|don.t message me|mujhe message mat karo|मैसेज बंद करो|செய்திகளை நிறுத்துங்கள்)[!. ]*",
        s,
    ) or re.fullmatch(
        r"(please )?(stop(?: please| bhejna band karo| messages| texting me)?|स्टॉप|स्टाप|unsubscribe|opt out|stop messaging me|message mat karo|बंद करो|நிறுத்து)[.! ]*",
        s,
    )
