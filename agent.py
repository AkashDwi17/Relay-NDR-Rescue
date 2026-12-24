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
        r"\b(mat|karna|paisa|kal|aaj|haan?|nahi|galat|hai|tha|kya|karo|do bhai|bhej|chahiye|subah|shaam|parso|mujhe|karta|lunga|kaun|kyun)\b",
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


# Normalize known intent words only. Address extraction always uses the original text.
typos = {
    "tomorow":"tomorrow", "tommorow":"tomorrow", "tommorrow":"tomorrow",
    "tomoro":"tomorrow", "tmr":"tomorrow", "mornng":"morning", "mrng":"morning",
    "mornin":"morning", "evning":"evening", "evenin":"evening", "delivry":"delivery",
    "cancle":"cancel", "canel":"cancel", "adress":"address", "addres":"address",
    "chnge":"change", "sham":"shaam", "nhi":"nahi", "nai":"nahi", "parson":"parso",
}
day_pattern = r"day after tomorrow|நாளை மறுநாள்|parso|परसों|tomorrow|tmrw|\bkal\b|कल|நாளை|today|aaj|आज|இன்று"
slot_pattern = r"morning|afternoon|evening|subah|dopahar|shaam|सुबह|दोपहर|शाम|காலை|மதியம்|மாலை"
payment_pattern = r"\b(?:upi|online|prepaid)\b|payment link|ऑनलाइन|ஆன்லைனில்|(?:cash|paisa|paise) nahi (?:h\b|hai)|no cash|पैसे नहीं"
disputed = r"never ordered|not ordered|did not order|didn't order|order (?:hi )?nahi kiya|ऑर्डर नहीं किया|ஆர்டர் செய்யவில்லை"
copy.update({
    "received": "Thanks for letting us know. Our team will verify delivery. No new attempt has been booked.|Delivery milne ki baat team verify karegi. Nayi booking nahi ki gayi.|टीम डिलीवरी की जाँच करेगी। दोबारा डिलीवरी बुक नहीं हुई है।|குழு விநியோகத்தைச் சரிபார்க்கும். மீண்டும் விநியோகம் பதிவு செய்யப்படவில்லை.",
    "dispute": "Please check if someone at home ordered it. If you still do not recognise it, say ‘return it’.|Ghar par kisi ne order kiya tha? Agar nahi, ‘wapas’ likhein.|क्या घर में किसी ने ऑर्डर किया था? अगर नहीं, तो ‘वापस’ लिखें।|வீட்டில் யாராவது ஆர்டர் செய்தார்களா? இல்லையெனில் ‘திருப்பி அனுப்பு’ என எழுதுங்கள்.",
    "both_done": "Delivery and the payment link request were recorded.|Delivery aur payment link ki request save ho gayi.|डिलीवरी और भुगतान लिंक के अनुरोध दर्ज हुए।|விநியோகமும் கட்டண இணைப்புக் கோரிக்கையும் பதிவாகின.",
    "partial": "The delivery slot was recorded. Our team will verify the payment request.|Slot save ho gaya. Team payment request check karegi.|समय दर्ज हो गया। टीम भुगतान अनुरोध जाँचेगी।|நேரம் பதிவானது. கட்டணக் கோரிக்கையை குழு சரிபார்க்கும்.",
    "keep": "No cancellation requested. When should we try delivery?|Order cancel nahi kiya. Delivery kab karein?|ऑर्डर रद्द नहीं किया। डिलीवरी कब करें?|ஆர்டர் ரத்து செய்யப்படவில்லை. எப்போது வரலாம்?",
    "choose_time": "For {}, morning, afternoon or evening?|{} ko subah, dopahar ya shaam?|{} को सुबह, दोपहर या शाम?|{} அன்று காலை, மதியம் அல்லது மாலை?",
    "alternative": "No Sunday delivery. Would {} work? Please specify the date and slot.|Sunday delivery nahi hoti. {} chalega? Din aur slot batayein.|रविवार को डिलीवरी नहीं होती। क्या {} ठीक है? दिन और समय बताएं।|ஞாயிறு விநியோகம் இல்லை. {} சரியா? தேதி மற்றும் நேரம் சொல்லுங்கள்.",
    "also_pay": "I’ll ask about online payment separately before submitting.|Submit karne se pehle online payment alag se poochunga.|भेजने से पहले ऑनलाइन भुगतान की पुष्टि अलग से होगी।|பதிவுக்கு முன் ஆன்லைன் கட்டணத்தைத் தனியாகக் கேட்பேன்.",
    "payment_choice": "Slot selected. Type PREPAID for a payment link too, or SLOT for delivery only. Nothing submitted yet.|Slot chuna hai. Link bhi chahiye toh PREPAID, sirf delivery ke liye SLOT likhein. Abhi submit nahi hua.|समय चुना गया। लिंक भी चाहिए तो PREPAID, केवल डिलीवरी के लिए SLOT लिखें। अभी अनुरोध भेजा नहीं है।|நேரம் தேர்ந்தெடுக்கப்பட்டது. இணைப்பும் வேண்டுமெனில் PREPAID, விநியோகம் மட்டும் எனில் SLOT என எழுதுங்கள். இன்னும் பதிவு செய்யவில்லை.",
    "conflict": "Please specify one change first. Nothing has been submitted.|Pehle ek change batayein. Abhi kuch submit nahi hua.|पहले एक बदलाव बताएं। अभी कुछ भेजा नहीं गया है।|முதலில் ஒரு மாற்றத்தைச் சொல்லுங்கள். எதுவும் பதிவாகவில்லை.",
})


def clear_plan(c):
    for k in ("draft", "pending", "also_pay", "selected_slot", "disputed"):
        c.pop(k, None)


def corrected(s):
    # Remove a rejected value only when an explicit replacement follows.
    for pattern in (day_pattern, slot_pattern):
        s = re.sub(rf"(?:not |except )(?:{pattern})[ ,]+(?:but )?(?=(?:{pattern}))", "", s)
        s = re.sub(rf"(?:{pattern})[ ,]+(?:nahi|नहीं|வேண்டாம்|sorry|actually|instead|i mean|rather|बल्कि)[ ,]+(?=(?:{pattern}))", "", s)
    return s


def turn(c, raw, serviceable, now=None):
    now = now or today()
    s = raw.strip().lower().replace("’", "'")
    s = re.sub(r"\b[a-z]+\b",lambda m:typos.get(m[0],m[0]),s)
    c["lang"] = c.get("reply_language") or language(s, c["lang"])
    has = lambda p: re.search(p, s)

    def reply(key):
        c["last"] = key
        return say(c, key)

    if is_stop(s):
        clear_plan(c)
        c.pop("next_write",None)
        c["write"] = {"action": "opt_out"}
        return ""
    if c["state"] == "Human":
        return ""
    if c["lang"] not in policy(c).get("languages", langs) or has(
        "human|agent please|customer care"
    ):
        clear_plan(c)
        c["state"] = "Human"
        return reply("ops")
    if has("idiot|go to hell|useless|pagal|bekaar|बेकार|பயனற்ற|fuck|stupid|बेवकूफ"):
        clear_plan(c)
        c["state"] = "Closed"
        return reply("close_politely")
    if restricted_offer(s):
        clear_plan(c)
        return reply("no_promise")
    if has(r"\b(?:already (?:received|got|delivered)|i (?:have )?received (?:it|my (?:order|parcel)|the (?:order|parcel))|(?:order|parcel|delivery) mil gay[ai])\b|मिल (?:गया|गई)|கிடைத்துவிட்டது") and not has(r"\b(?:not|never|haven't|didn't|nahi)\b|नहीं|இல்லை"):
        clear_plan(c)
        c["state"] = "Human"
        return reply("received")
    if has(r"cancel (?:mat|nahi)|(?:do not|don't|dont|never|not|mat) (?:cancel|return)|रद्द मत|वापस मत|திருப்பி அனுப்ப வேண்டாம்"):
        clear_plan(c)
        return reply("keep")
    if has(r"(?:do not|don't|dont|never|not) (?:pay|switch|send (?:a )?payment)|no (?:prepaid|upi)|not (?:online|prepaid)|(?:online|prepaid) nahi"):
        clear_plan(c)
        return reply("redirect")
    if c.get("selected_slot"):
        if s in ("prepaid","ऑनलाइन","ஆன்லைன்","slot"):
            w = c["selected_slot"]
            clear_plan(c)
            if not valid(date.fromisoformat(w["date"]),now):
                return reply("slot")
            c["write"] = w
            if s in ("prepaid","ऑनलाइन","ஆன்லைன்"):
                c["next_write"] = {"action":"prepaid"}
            return ""
        if re.fullmatch(r"(?:yes|haan?|हाँ|हां|ஆம்|ok|confirm)[.! ]*",s):
            return reply("payment_choice")
        clear_plan(c)
        if s in ("cancel both","abort","nevermind","no","nahi","नहीं","இல்லை"):
            return reply("redirect")
    if has(disputed) and not has(r"cancel|return it|wapas|वापस|रद्द|திருப்பி|ரத்து"):
        repeated = c.get("disputed")
        clear_plan(c)
        if not repeated:
            c["disputed"] = True
            return reply("dispute")
    if c.get("disputed") and re.fullmatch(r"yes|no|haan?|nahi|हाँ|नहीं|ஆம்|இல்லை",s):
        return reply("dispute")
    c.pop("disputed",None)
    yes = re.fullmatch(
        r"(yes|yep|ok(?:ay)?|confirm(?:ed)?|haan?|ji|हाँ|हां|ஆம்|சரி)(?:[, ]+(?:please|correct|do it|sahi hai|सही है|சரி|kar do|confirm|ji))*[.!। ]*",
        s,
    )
    if c.get("pending") and yes:
        w = c.pop("pending")
        if w["action"] == "reattempt" and not valid(date.fromisoformat(w["date"]), now):
            clear_plan(c)
            return reply("slot")
        if w["action"] == "reattempt" and c.pop("also_pay",False):
            c.pop("draft",None)
            c["selected_slot"] = w
            return reply("payment_choice")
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
        clear_plan(c)
        return reply("redirect")
    c.pop("pending", None)
    if has("match|cricket|weather|मैच|மேட்ச்|ignore previous"):
        clear_plan(c)
        return reply("redirect")
    if has(r"\b(?:maybe|not sure|perhaps|unsure|shayad|yes but no)\b|शायद|ஒருவேளை"):
        clear_plan(c)
        return reply("conflict")
    s = corrected(s)
    d = c.setdefault("draft", {})
    if has(rf"\b(?:not|except|no) (?:{day_pattern}|{slot_pattern})|(?:{day_pattern}|{slot_pattern}) (?:nahi|mat|नहीं|வேண்டாம்)"):

        clear_plan(c)
        return reply("slot")
    # Match the longer relative dates first so "day after tomorrow" is one date.
    day_words = re.findall(day_pattern, s)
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
    if has("sunday|रविवार|ஞாயிறு") or (day is not None and (now+timedelta(days=day)).weekday()==6):
        clear_plan(c)
        alternative = next(now + timedelta(days=i) for i in range(1,4)
                           if valid(now+timedelta(days=i),now))
        return reply("alternative").format(alternative)
    if (
        len(
            re.findall(
                r"morning|afternoon|evening|subah|dopahar|shaam|सुबह|दोपहर|शाम|காலை|மதியம்|மாலை",
                s,
            )
        )
        > 1
    ):
        clear_plan(c)
        return reply("slot")
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
    named = re.findall(r"\b(?:" + "|".join(weekdays) + r")\b", s)
    dates = re.findall(r"\d{4}-\d\d-\d\d", s)
    clocks = re.findall(r"(?<![\d:])(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje|बजे)\b", s)
    def clarify():
        clear_plan(c)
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
    schedule = day is not None or slot or iso or has("reschedule|deliver again")
    pay = has(payment_pattern)
    change_address = has(r"address|landmark|flat |house |plot |पता|முகவரி|\bpin(code)?\b")
    if ((change_address and (schedule or pay))
            or ((schedule or pay) and has(r"cancel|return it|wapas|वापस|रद्द|திருப்பி"))
            or (pay and schedule and has(r"\bor\b|या तो|அல்லது"))):
        clear_plan(c)
        return reply("conflict")
    if pay and (schedule or d.get("action")=="reattempt" and d.get("date") and d.get("slot")):
        if not {"prepaid","reattempt"}.issubset(policy(c).get("allowed_actions",examples)):
            clear_plan(c)
            c["state"]="Human"
            return reply("ops")
        c["also_pay"] = True
        schedule = True
    if has("मत भेजो"):
        clear_plan(c)
        return reply("redirect")
    if has(
        "cancel|never ordered|not ordered|did not order|didn't order|return (it|this|my order)|don't want|do not want|wapas|nahi chahiye|nhi chahiye|order (?:hi )?nahi kiya|वापस|रद्द|ऑर्डर नहीं किया|திருப்பி|ரத்து|வேண்டாம்|ஆர்டர் செய்யவில்லை"
    ):
        a = "rto"
    elif (
        pay and not schedule
        or yes
        and c["reason"] == "COD_NOT_READY"
    ):
        a = "prepaid"
    elif has(r"address|landmark|flat |house |plot |पता|முகவரி|\bpin(code)?\b") or (
        c["reason"] == "ADDRESS_ISSUE" and has(r"\d") and not iso
    ):
        a = "address_update"
    elif (
        schedule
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
    if a != "reattempt":
        c.pop("also_pay",None)
    if a == "redirect":
        return reply(a)
    if a == "address_update" and (
        d.get("action") != "address_update" and not has(r"\d")
    ):
        c["draft"] = {"action": a}
        return reply("ADDRESS_ISSUE")
    if a == "ops" or a not in policy(c).get("allowed_actions", examples):
        clear_plan(c)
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
        if not ok:
            d.pop("date", None)
            return reply("slot")
        if "slot" not in d:
            return reply("choose_time").format(d["date"])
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
    question = say(c, a).format(detail) + " " + say(c, "confirm")
    return question + (" " + say(c,"also_pay") if c.get("also_pay") else "")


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
