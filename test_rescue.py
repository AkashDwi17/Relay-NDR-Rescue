import os, unittest, uuid
from unittest.mock import patch
from datetime import date
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

os.environ.update(
    TMS_BASE_URL="http://127.0.0.1:8090",
    DATABASE_URL="", REQUIRE_POSTGRES="false", RELAY_ACCOUNTS_B64="", VOICE_MODE="off",
    DB=":memory:",
    DEMO="true",
    ENABLE_EVAL="true",
    AUTH_DB=":memory:",
    GEMINI_API_KEY="",
    PYTHON_DOTENV_DISABLED="1",
    DATA_KEY=Fernet.generate_key().decode(),
)
import main, agent, mock_tms, tms

import desk_auth

api = TestClient(main.app, base_url="https://testserver")
desk = TestClient(main.app, base_url="https://testserver", headers={"X-Relay": "desk"})
TEST_PHONE, TEST_FROM = "+12025550123", "+12025550124"
password = uuid.uuid4().hex
for role in desk_auth.roles:
    desk_auth.provision(role + "@example.org", role, password)


def sign(client, role="admin", remember=False):
    return client.post(
        "/api/auth/login",
        json={
            "email": role + "@example.org",
            "password": password,
            "remember": remember,
            "role": role,
        },
    )


sign(desk).raise_for_status()
sandbox = TestClient(mock_tms.app)
hooks = "/api/eval/conversations"


class Tests(unittest.TestCase):
    def setUp(self):
        self.key = uuid.uuid4().hex
        self.awb = mock_tms.rows[0]["awb"]
        ctx = patch(
            "tms.httpx.request",
            side_effect=lambda method, url, **kw: sandbox.request(
                method,
                url.removeprefix(tms.base),
                headers=kw["headers"],
                json=kw["json"],
            ),
        )
        self.http = ctx.start()
        self.addCleanup(ctx.stop)
        ctx = patch("tms.time.sleep")
        ctx.start()
        self.addCleanup(ctx.stop)
        ctx = patch.dict(os.environ, TMS_API_KEY=self.key, LOOKUP="/v1/shipments/{awb}")
        ctx.start()
        self.addCleanup(ctx.stop)
        self.id = self.begin()["conversation_id"]

    def begin(self):
        r = api.post(hooks, json=dict(awb=self.awb, tms_api_key=self.key))
        self.assertEqual(r.status_code, 200)
        return r.json()

    def send(self, text):
        return api.post(f"{hooks}/{self.id}/messages", json={"text": text}).json()[
            "messages"
        ]

    def receipts(self):
        return sandbox.get("/receipts", headers={"X-API-Key": self.key}).json()

    @patch("agent.today", return_value=date(2026,12,24))
    def test_received_invalidates_slot(self, clock):
        self.send("tomorrow evening")
        self.send("I already received my order")
        self.send("yes")
        c=main.load(self.id)
        self.assertEqual(c["state"],"Human")
        self.assertNotIn("pending",c)
        self.assertNotIn("draft",c)
        self.assertFalse(self.receipts())

    @patch("agent.today", return_value=date(2026,12,24))
    def test_explicit_slot_correction(self, clock):
        self.send("Tomorrow morning, sorry evening")
        self.send("Yes")
        self.assertEqual(self.receipts()[0]["body"],{"date":"2026-12-25","slot":"evening"})

    @patch("agent.today", return_value=date(2026,12,24))
    def test_replace_negated_day(self, clock):
        self.send("Kal nahi parso aana")
        self.assertEqual(main.load(self.id)["draft"]["date"],"2026-12-26")
        self.send("subah")
        self.send("haan")
        self.assertEqual(self.receipts()[0]["body"],{"date":"2026-12-26","slot":"morning"})

    def test_disputed_then_insists(self):
        self.send("I never ordered this")
        self.assertNotIn("pending",main.load(self.id))
        self.send("I never ordered this")
        self.assertEqual(main.load(self.id)["pending"]["action"],"rto")
        self.assertFalse(self.receipts())
        self.send("yes")
        self.assertEqual(self.receipts()[0]["action"],"rto")

    def test_cancel_negation(self):
        self.send("cancle my order")
        self.assertEqual(main.load(self.id)["pending"]["action"],"rto")
        self.send("cancel mat karna")
        self.assertEqual(main.load(self.id)["last"],"keep")
        self.send("yes")
        self.assertFalse(self.receipts())

    @patch("agent.today", return_value=date(2026,12,24))
    def test_two_actions_separate_consent(self, clock):
        self.send("Tomorrow evening and pay online")
        self.send("yes")
        self.send("yes")
        self.assertFalse(self.receipts())
        self.send("PREPAID")
        self.send("PREPAID")
        self.assertEqual([r["action"] for r in self.receipts()],["reattempt","prepaid"])
        self.assertEqual(main.load(self.id)["outcome"]["payment"],"prepaid")

    @patch("agent.today", return_value=date(2026,12,24))
    def test_payment_partial_retry(self, clock):
        self.send("tomorrow morning and pay online")
        self.send("yes")
        with patch.object(tms.TMS,"write",side_effect=[None,tms.Failure(),None]) as send:
            self.send("PREPAID")
            c=main.load(self.id)
            self.assertEqual(c["state"],"Review")
            self.assertEqual(c["write"]["action"],"prepaid")
            desk.post(f"/api/cases/{self.id}/retry",json={"text":"retry"}).raise_for_status()
            self.assertEqual([call.args[1]["action"] for call in send.call_args_list],
                             ["reattempt","prepaid","prepaid"])
            self.assertEqual(send.call_args_list[1].args[2],send.call_args_list[2].args[2])

    @patch("agent.today", return_value=date(2026,12,24))
    def test_delivery_only_choice(self, clock):
        for text in ["tomorow mornng and pay online","yes","SLOT"]:
            self.send(text)
        self.assertEqual([r["action"] for r in self.receipts()],["reattempt"])

    @patch("agent.today", return_value=date(2026,12,24))
    def test_stop_aborts_both(self, clock):
        for text in ["tomorrow evening and pay online","yes","STOP","PREPAID"]:
            self.send(text)
        self.assertEqual([r["action"] for r in self.receipts()],["opt-out"])

    def test_spelling_variants(self):
        for text,key,value in [
            ("tomorow mornng","slot","morning"),("delivry tommorow","date","2026-12-25"),
            ("kal sham ko ana","slot","evening"),("paisa nhi h","action","prepaid"),
            ("adress chnge","action","address_update"),("cancle my order","action","rto"),
            ("कल शाम 5 बजे आना","slot","evening"),("நாளை காலை வாருங்கள்","slot","morning"),
            ("Cash nahi hai, online kar sakta hu?","action","prepaid")]:
            with self.subTest(text=text):
                c=dict(brand="Wakefit",lang="en",state="Waiting",reason="CUSTOMER_NOT_REACHABLE")
                agent.turn(c,text,lambda p:True,date(2026,12,24))
                self.assertEqual(c["draft"][key],value)

    @patch("agent.today", return_value=date(2026,12,24))
    def test_context_switch_before_confirmation(self, clock):
        self.send("tomorrow morning")
        self.send("Haan but address change karna hai")
        self.assertEqual(main.load(self.id)["draft"]["action"],"address_update")
        self.send("yes")
        self.assertFalse(self.receipts())

    @patch("agent.today", return_value=date(2026,12,24))
    def test_sunday_alternative_and_ambiguity(self, clock):
        self.assertIn("2026-12-25",self.send("Sunday ko aana")[0]["text"])
        self.send("tomorrow morning")
        self.send("maybe yes")
        self.send("yes")
        self.assertFalse(self.receipts())

    def test_closed_case_survives_poll_and_cache_reload(self):
        row = dict(mock_tms.rows[0], ndr_id="retained", awb="retained")
        other = dict(row, ndr_id="open", awb="open")
        main.ingest_page([row,other], self.key)
        c = main.start(row,self.key)
        with patch.object(main.TMS, "write") as write:
            main.deliver(c["id"], "pay online")
            main.deliver(c["id"], "yes")
            main.ingest_page([other], self.key)
            main.ingest_page([row,other], self.key)
            main._queue = None
            saved = [r for r in main.queue_snapshot() if r["id"] == c["id"]]
            self.assertEqual([r["state"] for r in saved], ["Resolved"])
            write.assert_called_once()

    def test_postgres_required(self):
        with patch.dict(os.environ, DATABASE_URL="", REQUIRE_POSTGRES="true"):
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL missing"):
                main.Store(main.cipher)

    def test_postgres_requires_remote_tls(self):
        with patch.dict(os.environ, DATABASE_URL="postgresql://example.org/db?sslmode=disable"):
            with self.assertRaisesRegex(RuntimeError, "sslmode"):
                main.Store(main.cipher)

    def test_evaluation_tenant_isolation(self):
        foreign = api.post(
            hooks, json=dict(awb=self.awb, tms_api_key=uuid.uuid4().hex)
        ).json()["conversation_id"]
        self.assertNotEqual(foreign, self.id)
        self.assertEqual(desk.get("/api/cases/" + foreign).status_code, 404)
        self.assertEqual(
            desk.post(
                "/api/cases/" + foreign + "/take", json={"text": "take"}
            ).status_code,
            404,
        )
        self.assertNotIn(
            foreign, [r["id"] for r in desk.get("/api/cases").json()["rows"]]
        )

    def silent(self):
        c = main.load(self.id)
        for n in [1, 2]:
            main.tick(c, c["created"] + main.interval * n + 0.25 * n)
        main.save(c)
        return c

    def test_voice_simulated_once(self):
        self.silent()
        with (
            patch.dict(os.environ, VOICE_MODE="simulate"),
            patch("voice.httpx.post") as post,
        ):
            main.voice_fallback(self.id)
            main.voice_fallback(self.id)
            post.assert_not_called()
        c = main.load(self.id)
        self.assertEqual(c["voice"], "Simulated")
        self.assertEqual(sum(e["label"] == "Voice · Simulated" for e in c["events"]), 1)
        self.assertEqual(c["state"], "Human")

    def test_voice_stop(self):
        self.silent()
        self.send("स्टॉप")
        with patch.dict(os.environ, VOICE_MODE="simulate"):
            main.voice_fallback(self.id)
        self.assertNotIn("voice", main.load(self.id))
        self.assertEqual(main.load(self.id)["state"], "Opted out")

    def test_voice_reply_during_handoff(self):
        self.silent()
        self.send("Hello")
        with patch.dict(os.environ, VOICE_MODE="simulate"):
            main.voice_fallback(self.id)
        self.assertNotIn("voice", main.load(self.id))

    def test_voice_consent_and_match(self):
        import voice

        c = self.silent()
        c["voice_match"] = voice.match("+12025550123")
        with patch.dict(
            os.environ,
            VOICE_MODE="customer",
            VOICE_AWB=self.awb,
            VOICE_TO=TEST_PHONE,
            VOICE_CONSENT="false",
        ):
            self.assertFalse(voice.eligible(c))
            os.environ["VOICE_CONSENT"] = "true"
            self.assertTrue(voice.eligible(c))
            os.environ["VOICE_TO"] = "+12025550124"
            self.assertFalse(voice.eligible(c))
            os.environ["VOICE_MODE"] = "test"
            self.assertTrue(voice.eligible(c))
            c["source"] = "evaluation"
            self.assertFalse(voice.eligible(c))

    def test_voice_provider_timeout(self):
        import httpx

        self.silent()
        with (
            patch.dict(
                os.environ,
                VOICE_MODE="test",
                VOICE_AWB=self.awb,
                VOICE_TO=TEST_PHONE,
                VOICE_CONSENT="true",
                TWILIO_ACCOUNT_SID="AC" + "1" * 32,
                TWILIO_AUTH_TOKEN="fixture",
                TWILIO_FROM=TEST_FROM,
            ),
            patch("voice.httpx.post", side_effect=httpx.ReadTimeout("test")) as post,
        ):
            main.voice_fallback(self.id)
            main.voice_fallback(self.id)
            self.assertEqual(post.call_count, 1)
            self.assertEqual(main.load(self.id)["voice"], "Unverified")

    def test_voice_hindi_acceptance(self):
        import httpx

        c = self.silent()
        c["lang"] = "hi"
        main.save(c)
        with (
            patch.dict(
                os.environ,
                VOICE_MODE="test",
                VOICE_AWB=self.awb,
                VOICE_TO=TEST_PHONE,
                VOICE_CONSENT="true",
                TWILIO_ACCOUNT_SID="AC" + "1" * 32,
                TWILIO_AUTH_TOKEN="fixture",
                TWILIO_FROM=TEST_FROM,
            ),
            patch(
                "voice.httpx.post",
                return_value=httpx.Response(201, json={"sid": "fixture"}),
            ) as post,
        ):
            main.voice_fallback(self.id)
            self.assertEqual(main.load(self.id)["voice"], "Provider accepted")
            data = post.call_args.kwargs["data"]
            self.assertIn("नमस्ते", data["Twiml"])
            self.assertNotIn(self.awb, data["Twiml"])

    def test_retry_after_commit(self):
        self.assertEqual(self.begin()["conversation_id"], self.id)
        with patch("agent.today", return_value=date(2026, 12, 21)):
            self.send("kal subah")
            self.assertFalse(self.receipts())
            self.send("haan")
            self.send("haan")
        self.assertEqual(len(self.receipts()), 1)
        self.assertEqual(
            self.receipts()[0]["body"], {"date": "2026-12-22", "slot": "morning"}
        )
        attempts = [
            x.kwargs["headers"]["Idempotency-Key"]
            for x in self.http.call_args_list
            if x.args[0] == "POST"
        ]
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len(set(attempts)), 1)

    def test_pin(self):
        self.send("Flat 7, Park Road, near Mall, 999999")
        self.assertFalse(main.load(self.id).get("pending"))
        self.send("560100")
        self.send("yes")
        self.assertEqual(self.receipts()[0]["body"]["landmark"], "Mall")

    def test_stop(self):
        self.assertTrue(self.send("STOP"))
        self.assertEqual(self.send("hi"), [])
        self.assertEqual(self.begin()["messages"], [])
        self.assertEqual(self.receipts()[0]["action"], "opt-out")

    def test_abuse(self):
        self.send("idiots")
        self.assertFalse(self.receipts())
        self.assertEqual(main.load(self.id)["state"], "Closed")

    def test_sunday(self):
        with patch("agent.today", return_value=date(2026, 12, 19)):
            self.send("tomorrow morning")
            self.send("yes")
        self.assertFalse(self.receipts())

    def test_handoff(self):
        url = "/api/cases/" + self.id + "/take"
        self.assertEqual(api.post(url, json={"text": "take"}).status_code, 401)
        self.assertEqual(
            desk.post(url, json={"text": "take"}).status_code,
            200,
        )
        self.assertFalse(self.send("cancel"))
        self.send("STOP")
        self.assertEqual(self.receipts()[0]["action"], "opt-out")

    def test_resume_after_timeout(self):
        c = self.silent()
        c.pop("silence_handled", None)  # Existing DB
        main.save(c)
        url = "/api/cases/" + self.id
        desk.post(url + "/release", json={"text": "resume"}).raise_for_status()
        c = main.load(self.id)
        self.assertFalse(main.tick(c, c["created"] + 10 * main.interval))
        self.assertEqual(c["state"], "Waiting")
        self.assertEqual(len(c["messages"]), 2)
        self.assertFalse(c.get("answered"))

    def test_late_reply_metrics(self):
        self.silent()
        before = desk.get("/api/cases").json()
        with patch("agent.today", return_value=date(2026, 12, 21)):
            self.send("kal subah")
            self.assertEqual(main.load(self.id)["pending"]["action"], "reattempt")
            self.assertFalse(self.receipts())
            self.send("haan")
        after = desk.get("/api/cases").json()
        self.assertEqual(after["overview"]["replied"], before["overview"]["replied"] + 1)
        self.assertEqual(after["resolved"], before["resolved"] + 1)
        self.assertEqual(after["delivered"], before["delivered"])
        self.assertEqual(len(self.receipts()), 1)

    def test_timeout_desk_ownership(self):
        self.silent()
        desk.post("/api/cases/" + self.id + "/reply", json={"text": "Hello"}).raise_for_status()
        self.assertFalse(self.send("kal subah"))
        self.assertEqual(main.load(self.id)["state"], "Human")
        self.send("STOP")
        self.assertEqual(self.receipts()[0]["action"], "opt-out")

    def test_language_pending(self):
        url = "/api/chat/" + self.id
        with patch("agent.today", return_value=date(2026, 12, 21)):
            self.send("Tomorrow morning")
            pending = main.load(self.id)["pending"]
            for lang, word in [("hi", "सुबह"), ("ta", "காலை"), ("hinglish", "subah"), ("en", "morning")]:
                api.post(url + "/language", json={"language": lang}).raise_for_status()
                self.assertIn(word, api.get(url).json()["messages"][-1]["text"])
                self.assertEqual(main.load(self.id)["pending"], pending)
                self.assertFalse(self.receipts())
            self.send("हाँ")
            self.assertEqual(main.load(self.id)["lang"], "en")
            self.assertEqual(len(self.receipts()), 1)

    def test_language_preference_and_auto(self):
        url = "/api/chat/" + self.id
        api.post(url + "/language", json={"language": "ta"}).raise_for_status()
        view = api.get(url).json()
        self.assertEqual(view["language"], "ta")
        self.assertRegex(view["messages"][0]["text"], "[஀-௿]")
        self.assertFalse(main.load(self.id).get("answered"))
        self.assertEqual(len(view["messages"]), 1)
        self.assertRegex(self.send("tomorrow morning")[0]["text"], "[஀-௿]")
        api.post(url + "/language", json={"language": "auto"}).raise_for_status()
        self.send("कल सुबह")
        self.assertEqual(main.load(self.id)["lang"], "hi")

    def test_language_guards(self):
        url = "/api/chat/" + self.id + "/language"
        self.assertEqual(api.post(url, json={"language": "invalid"}).status_code, 422)
        with patch("agent.policy", return_value={"languages": ["en"]}):
            self.assertEqual(api.post(url, json={"language": "ta"}).status_code, 422)
        self.send("STOP")
        self.assertEqual(api.post(url, json={"language": "hi"}).status_code, 409)

    def test_language_under_takeover(self):
        desk.post("/api/cases/" + self.id + "/take", json={"text":"take"}).raise_for_status()
        api.post("/api/chat/" + self.id + "/language", json={"language":"hi"}).raise_for_status()
        self.assertFalse(self.send("Tomorrow morning"))
        self.assertEqual(main.load(self.id)["state"], "Human")
        self.assertFalse(self.receipts())

    def test_reminder(self):
        c = main.load(self.id)
        for i in range(1, 5):
            main.tick(c, c["created"] + main.interval * i)
        self.assertEqual(len(c["messages"]), 2)
        self.assertEqual(c["state"], "Human")

    def test_error(self):
        self.send("cancel it")
        with patch.object(tms.TMS, "write", side_effect=tms.Failure):
            self.send("yes")
        self.assertEqual(main.load(self.id)["state"], "Review")
        self.assertFalse(self.receipts())

    def test_pages(self):
        with patch.object(
            tms.TMS,
            "request",
            side_effect=[
                {"items": [{"ndr_id": x} for x in range(50)]},
                {"items": [{"ndr_id": 51}]},
            ],
        ):
            self.assertEqual(sum(map(len, tms.TMS(self.key).pages())), 51)

    def test_classifier_privacy(self):
        import model

        with (
            patch.dict(os.environ, GEMINI_API_KEY="fake", GEMINI_MODEL="test"),
            patch("model.httpx.post") as post,
        ):
            post.return_value.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": "address_update"}]}}]
            }
            self.assertEqual(
                model.infer(
                    "please change address Akash 9876543210 Flat 302 Shanti Nagar"
                ),
                "address_update",
            )
            prompt = str(post.call_args.kwargs["json"])
            for word in ["akash", "9876543210", "302", "shanti", "nagar"]:
                self.assertNotIn(word, prompt.lower())

    def test_cross_shipment_optout(self):
        row = dict(
            brand="A", reason_code="ADDRESS_ISSUE", customer={"phone": "9876543210"}
        )
        first = main.start(dict(row, awb="A", ndr_id="n1"))
        main.deliver(first["id"], "stop")
        other = main.start(dict(row, awb="B", ndr_id="n2"))
        self.assertEqual(other["messages"], [])

    def test_tamil(self):
        self.send("பணம் இல்லை. ஆன்லைனில் செலுத்தலாமா?")
        self.send("ஆம், சரி")
        self.assertEqual(self.receipts()[0]["action"], "prepaid")

    def test_negation(self):
        self.send("do not switch to prepaid")
        self.send("yes")
        self.assertEqual(self.receipts(), [])

    def test_stop_failed_sync(self):
        with patch.object(tms.TMS, "write", side_effect=tms.Failure):
            self.assertTrue(self.send("STOP sending me messages"))
        self.assertEqual(self.begin()["messages"], [])
        self.assertEqual(self.send("hi"), [])

    def test_ambiguous_slots(self):
        with patch("agent.today", return_value=date(2026,12,23)):
            for line in ["tomorrow at 12 am", "today or tomorrow morning",
                         "tomorrow morning 6 pm", "tomorrow at 2 pm or 5 pm",
                         "कल सुबह 6 pm", "tomorrow 11:65 pm"]:
                self.send(line)
                self.assertFalse(main.load(self.id).get("pending"), line)
            self.send("yes")
            self.assertFalse(self.receipts())

    def test_day_after_and_noon(self):
        with patch("agent.today", return_value=date(2026,12,26)):
            self.send("day after tomorrow 12 pm")
            d = main.load(self.id)["pending"]
            self.assertEqual((d["date"],d["slot"]),("2026-12-28","afternoon"))

    def test_no_accidental_return(self):
        for text in ["don’t cancel it", "dont return it", "वापस मत भेजो", "திருப்பி அனுப்ப வேண்டாம்"]:
            self.send(text)
            self.assertFalse(main.load(self.id).get("pending"),text)
        self.assertFalse(self.receipts())

    def test_stale_chat_and_stop(self):
        url = "/api/chat/" + self.id
        self.send("cancel order")
        snapshot = api.get(url).json()
        self.assertTrue(snapshot["confirming"])
        self.send("pay online")
        payload = dict(text="yes",seen_messages=len(snapshot["messages"]))
        self.assertEqual(api.post(url,json=payload).status_code,409)
        self.assertFalse(self.receipts())
        payload["text"]="STOP"
        api.post(url,json=payload).raise_for_status()
        self.assertEqual(self.receipts()[0]["action"],"opt-out")
        self.assertFalse(main.load(self.id).get("pending"))

    def test_desk_offer_guard(self):
        path = "/api/cases/" + self.id
        desk.post(path + "/take",json={"text":"take"}).raise_for_status()
        for text in ["पैसे वापस मिलेंगे", "பணம் திரும்ப", "Free delivery", "Paise wapas"]:
            self.assertEqual(desk.post(path+"/reply",json={"text":text}).status_code,400)

    def test_health(self):
        status = api.get("/health").json()
        self.assertTrue(status["evaluation_enabled"])
        self.assertEqual(status["mode"],"demo")
        self.assertIn("feed_status", status)

    def test_warm_overview(self):
        main.queue_snapshot()
        with patch("main.decode",side_effect=AssertionError("decrypted queue twice")):
            with patch.dict(os.environ,PILOT_COST_INR="invalid"):
                self.assertIsNone(desk.get("/api/cases").json()["cost"])
        for item in main.queue_snapshot():
            self.assertTrue({"key","messages","events","contact","draft"}.isdisjoint(item))

    def test_clock(self):
        with patch("agent.today", return_value=date(2026, 12, 21)):
            self.send("kal 2 baje aana")
            self.send("haan")
        self.assertEqual(self.receipts()[0]["body"]["slot"], "afternoon")

    def test_no_stale_confirmation(self):
        self.send("cancel order")
        for action in ("take", "release"):
            desk.post(
                f"/api/cases/{self.id}/{action}",
                json={"text": "ok"},
            ).raise_for_status()
        self.send("yes")
        self.assertEqual(self.receipts(), [])

    def test_final_disposition(self):
        self.send("pay online")
        self.send("yes")
        path = f"/api/cases/{self.id}/delivered"
        for expected in [200, 409]:
            self.assertEqual(
                desk.post(
                    path,
                    json={"text": "verified"},
                ).status_code,
                expected,
            )
        self.assertEqual(desk.get("/api/cases/" + self.id).json()["final"], "delivered")

    def test_pending_write_not_success(self):
        import httpx

        with patch(
            "tms.httpx.request", return_value=httpx.Response(202, json={"queued": True})
        ):
            with self.assertRaises(tms.Failure):
                tms.TMS(self.key).request("/action", {}, "operation")


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(
            main.app, base_url="https://testserver", headers={"X-Relay": "desk"}
        )

    def test_cookie_and_logout(self):
        r = sign(self.client, remember=True)
        header = r.headers["set-cookie"].lower()
        for flag in ["httponly", "secure", "samesite=strict", "max-age=604800"]:
            self.assertIn(flag, header)
        token = self.client.cookies.get("relay_session")
        self.assertEqual(self.client.get("/api/cases").status_code, 200)
        self.client.post("/api/auth/logout").raise_for_status()
        self.assertEqual(
            api.get(
                "/api/cases", headers={"cookie": "relay_session=" + token}
            ).status_code,
            401,
        )

    def test_no_legacy_token(self):
        self.assertEqual(
            api.get(
                "/api/cases", headers={"Authorization": "Bearer secret"}
            ).status_code,
            401,
        )

    def test_session_expiry(self):
        response = sign(self.client)
        self.assertNotIn("max-age", response.headers["set-cookie"].lower())
        with patch("desk_auth.time.time", return_value=5000000000):
            self.assertEqual(self.client.get("/api/cases").status_code, 401)

    def test_judge_isolation(self):
        sign(self.client, "judge").raise_for_status()
        rows = self.client.get("/api/cases").json()["rows"]
        self.assertTrue(all(r["id"].startswith("sample-") for r in rows))
        self.assertEqual(self.client.get("/api/cases/real").status_code, 404)
        self.assertEqual(
            self.client.post(
                "/api/cases/sample-0/take", json={"text": "take"}
            ).status_code,
            403,
        )

    def test_judge_outcome(self):
        sign(self.client, "judge").raise_for_status()
        def replay(*lines):
            return self.client.post("/api/judge/replay", json=dict(
                language="en", reason="CUSTOMER_NOT_REACHABLE", turns=list(lines)
            )).json()
        with patch("agent.today", return_value=date(2026, 12, 21)), patch("main.commit") as write:
            self.assertEqual(replay("Tomorrow morning")["pending"]["action"], "reattempt")
            result = replay("Tomorrow morning", "yes")
            self.assertEqual(result["state"], "Resolved")
            self.assertIsNone(result["pending"])
            self.assertEqual(result["outcome"]["slot"], "morning")
            self.assertEqual(replay("STOP")["state"], "Opted out")
            write.assert_not_called()

    def test_judge_hindi_silence(self):
        sign(self.client, "judge").raise_for_status()
        with patch("voice.httpx.post") as post:
            res = self.client.post(
                "/api/judge/replay",
                json=dict(
                    language="hi",
                    reason="CUSTOMER_NOT_REACHABLE",
                    turns=[],
                    silence=True,
                ),
            ).json()
            self.assertEqual(res["voice_preview"][0], "hi-IN")
            self.assertEqual(res["state"], "Human")
            self.assertEqual(len(res["messages"]), 2)
            post.assert_not_called()

    def test_operations_role(self):
        sign(self.client, "operations").raise_for_status()
        self.assertEqual(
            self.client.post(
                "/api/cases/any/retry", json={"text": "retry"}
            ).status_code,
            403,
        )

    def test_reset_revokes(self):
        email = "change@example.org"
        desk_auth.provision(email, "operations", password)
        self.client.post(
            "/api/auth/login",
            json={"email": email, "password": password, "role": "operations"},
        ).raise_for_status()
        desk_auth.provision(email, "operations", uuid.uuid4().hex, reset=True)
        self.assertEqual(self.client.get("/api/cases").status_code, 401)

    def test_cross_site(self):
        self.assertEqual(
            self.client.post(
                "/api/auth/login",
                headers={"Sec-Fetch-Site": "cross-site"},
                json={
                    "role": "admin",
                    "email": "admin@example.org",
                    "password": password,
                },
            ).status_code,
            403,
        )

    def test_bad_password(self):
        self.assertEqual(
            self.client.post(
                "/api/auth/login",
                json={
                    "role": "admin",
                    "email": "admin@example.org",
                    "password": "wrong",
                },
            ).status_code,
            401,
        )

    def test_role_mismatch(self):
        r = self.client.post(
            "/api/auth/login",
            json=dict(email="operations@example.org", password=password, role="admin"),
        )
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self.client.get("/api/cases").status_code, 401)

    def test_simulation_only(self):
        sign(self.client, "judge").raise_for_status()
        with patch("tms.httpx.request") as remote:
            r = self.client.post(
                "/api/judge/replay",
                json=dict(
                    language="en", reason="COD_NOT_READY", turns=["pay online", "yes"]
                ),
            )
            self.assertEqual(r.json()["outcome"]["action"], "prepaid")
            remote.assert_not_called()

    def test_official_adapter(self):
        import httpx

        with (
            patch.object(tms, "base", tms.OFFICIAL),
            patch(
                "tms.httpx.request",
                side_effect=[
                    httpx.Response(
                        200, json={"data": [{"ndr_id": "n"}], "next_page": None}
                    ),
                    httpx.Response(200, json={"ok": True}),
                ],
            ) as send,
        ):
            client = tms.TMS("example")
            self.assertEqual(len(list(client.pages())), 1)
            client.write({"awb": "sample"}, {"action": "prepaid"}, "stable")
            self.assertTrue(send.call_args.args[1].endswith("/sample/payment-mode"))
            self.assertEqual(
                send.call_args.kwargs["headers"],
                {"Authorization": "Bearer example", "Idempotency-Key": "stable"},
            )
            self.assertEqual(send.call_args.kwargs["json"], {"mode": "prepaid"})


class PublicDemoTests(unittest.TestCase):
    prefix = "/api/preview/"

    def visitor(self):
        return TestClient(main.app, base_url="https://testserver", headers={"X-Relay":"desk"})

    def setUp(self):
        flag = patch.dict(os.environ, PUBLIC_DEMO="true")
        flag.start()
        self.addCleanup(flag.stop)
        self.client = self.visitor()

    def test_flag_and_header(self):
        with patch.dict(os.environ, PUBLIC_DEMO="false"):
            self.assertEqual(self.client.get(self.prefix+"admin/cases").status_code,404)
        self.assertEqual(api.get(self.prefix+"admin/cases").status_code,404)
        self.assertTrue(self.client.get("/health").json()["public_demo"])

    def test_no_staff_session(self):
        for role in ["admin","operations","judge"]:
            data=self.client.get(self.prefix+role+"/cases").json()
            self.assertEqual(data["user"]["role"],role)
            self.assertTrue(all(r["id"].startswith("example-") for r in data["rows"]))
            self.assertEqual(self.client.get("/api/cases").status_code,401)
        self.assertEqual(self.client.get(self.prefix+"cases/real-id").status_code,404)
        self.assertEqual(self.client.post(self.prefix+"cases/example-1/retry",json={"text":"retry"}).status_code,409)

    def test_visitor_isolation_and_reset(self):
        url=self.prefix+"cases/example-1"
        self.client.post(url+"/take",json={"text":"take"}).raise_for_status()
        self.assertEqual(self.client.get(url).json()["state"],"Human")
        self.assertEqual(self.visitor().get(url).json()["state"],"Waiting")
        self.client.post(self.prefix+"reset").raise_for_status()
        self.assertEqual(self.client.get(url).json()["state"],"Waiting")

    def test_no_io(self):
        with (patch("main.commit") as commit, patch("main.save") as save,
              patch("main.load") as load, patch("tms.httpx.request") as remote,
              patch("model.infer") as infer, patch("voice.send") as call):
            url=self.prefix+"chat/example-1"
            for text in ["pay online","yes"]:
                self.client.post(url,json={"text":text}).raise_for_status()
            self.assertEqual(self.client.get(self.prefix+"admin/cases").json()["resolved"],3)
            self.assertEqual(self.client.post(self.prefix+"judge/replay",json={
                "language":"en","reason":"CUSTOMER_NOT_REACHABLE","turns":["STOP"]
            }).json()["state"],"Opted out")
            for mock in [commit,save,load,remote,infer,call]:
                mock.assert_not_called()

    def test_preview_handoff_and_stop(self):
        url=self.prefix+"chat/example-1"
        self.client.post(url+"/language",json={"language":"ta"}).raise_for_status()
        self.assertEqual(self.client.get(url).json()["lang"],"ta")
        self.client.post(self.prefix+"cases/example-1/take",json={"text":"take"}).raise_for_status()
        self.assertFalse(self.client.post(url,json={"text":"tomorrow"}).json()["messages"])
        self.client.post(url,json={"text":"STOP"}).raise_for_status()
        self.assertEqual(self.client.get(url).json()["state"],"Opted out")
        self.assertFalse(self.client.post(url,json={"text":"yes"}).json()["messages"])


class ReviewerTests(unittest.TestCase):
    root = "/api/review/"

    def browser(self):
        return TestClient(main.app,base_url="https://testserver",headers={"X-Relay":"desk"})

    def setUp(self):
        self.key = uuid.uuid4().hex
        self.client = self.browser()
        fixtures = [dict(awb=f"AWB{i}",ndr_id=f"NDR{i}",brand="Wakefit",
                         reason_code="CUSTOMER_NOT_REACHABLE",
                         customer={"preferred_language":"en"}) for i in range(90)]
        for i,row in enumerate(fixtures):
            row["reason_code"]=["CUSTOMER_NOT_REACHABLE","ADDRESS_ISSUE","COD_NOT_READY","CUSTOMER_REFUSED","FUTURE_DELIVERY_REQUESTED"][i%5]
        for change in (patch.dict(os.environ,REVIEW_TMS_KEY=self.key,TMS_API_KEY="staff"),
                       patch.object(main,"demo",False),patch("tms.official",return_value=True),
                       patch("main.review_starts",main.deque()),
                       patch("main.review_pages",side_effect=lambda client: iter([fixtures]))):
            change.start()
            self.addCleanup(change.stop)

    def test_isolation(self):
        a = self.client.get(self.root+"operations/cases").json()
        b = self.browser()
        other = b.get(self.root+"operations/cases").json()
        self.assertTrue(set(r["awb"] for r in a["rows"]).isdisjoint(r["awb"] for r in other["rows"]))
        alias = a["rows"][0]["id"]
        self.assertEqual(b.get(self.root+"operations/chat/"+alias).status_code,404)
        self.assertEqual(self.client.get("/api/chat/"+alias).status_code,404)
        self.assertEqual(self.client.get("/api/cases").status_code,401)
        self.assertEqual(self.client.post(self.root+"admin/cases/"+alias+"/take",json={"text":"take"}).status_code,404)
        self.assertNotIn(self.key,str(a))
        self.assertFalse(any(r["id"]==alias for r in main.queue_snapshot()))

    def test_confirmation_and_reload(self):
        row = self.client.get(self.root+"operations/cases").json()["rows"][0]
        url = self.root+"operations/chat/"+row["id"]
        with patch("main.TMS.write",autospec=True) as write:
            self.client.post(url,json={"text":"pay online"}).raise_for_status()
            write.assert_not_called()
            for _ in range(2):
                self.client.post(url,json={"text":"yes"}).raise_for_status()
            write.assert_called_once()
            self.assertEqual(write.call_args.args[0].key,self.key)
        main._queue = None
        admin = self.client.get(self.root+"admin/cases").json()
        self.assertEqual(admin["resolved"],1)
        self.assertEqual(admin["rows"][0]["id"],row["id"])
        self.assertFalse(any(r["awb"]==row["awb"] for r in main.cases({"role":"admin"})["rows"]))

    def test_controls(self):
        alias=self.client.get(self.root+"operations/cases").json()["rows"][0]["id"]
        case=self.root+"operations/cases/"+alias
        for action in ["take","reply","release"]:
            self.client.post(case+"/"+action,json={"text":"Hello"}).raise_for_status()
        for action in ["retry"]:
            self.assertEqual(self.client.post(case+"/"+action,json={"text":"x"}).status_code,403)
        self.client.post(self.root+"operations/chat/"+alias+"/language",json={"language":"ta"}).raise_for_status()
        self.assertEqual(self.client.get(case).json()["lang"],"ta")

    def test_no_staff_key_and_no_judge_writes(self):
        with patch.dict(os.environ,REVIEW_TMS_KEY="staff"):
            self.assertFalse(self.client.get("/health").json()["evaluator_access"])
            self.assertEqual(self.client.get(self.root+"operations/cases").status_code,404)
        with patch("main.TMS.write") as write:
            result=self.client.post(self.root+"judge/replay",json=dict(language="hi",
                reason="CUSTOMER_NOT_REACHABLE",turns=["STOP"]))
            self.assertEqual(result.json()["state"],"Opted out")
            write.assert_not_called()

    def test_more_shipments(self):
        url=self.root+"operations/"
        initial=self.client.get(url+"cases").json()["rows"]
        self.assertEqual(len(initial),20)
        self.assertEqual(len(set(r["reason"] for r in initial)),5)
        for expected in (35,50,50):
            self.assertEqual(self.client.post(url+"more").json()["total"],expected)
        rows=self.client.get(self.root+"admin/cases").json()["rows"]
        self.assertEqual(len(set(r["awb"] for r in rows)),50)
        self.assertEqual(rows[:20],initial)
        self.assertEqual(self.visitor_without_cookie_status(),409)

    def visitor_without_cookie_status(self):
        return self.browser().post(self.root+"operations/more").status_code

    def test_reviewer_disposition(self):
        url=self.root+"operations/"
        rows=self.client.get(url+"cases").json()["rows"]
        with patch("main.TMS.write") as write:
            for row,action in zip(rows,["delivered","returned"]):
                path=url+"cases/"+row["id"]+"/"
                self.assertEqual(self.client.post(path+action,json={"text":"ok"}).status_code,409)
                for text in ["pay online","yes"]:
                    self.client.post(url+"chat/"+row["id"],json={"text":text}).raise_for_status()
                self.client.post(path+action,json={"text":"ok"}).raise_for_status()
                self.assertEqual(self.client.post(path+"returned",json={"text":"ok"}).status_code,409)
            self.assertEqual(write.call_count,2)
        main._queue=None
        data=self.client.get(self.root+"admin/cases").json()
        self.assertEqual((data["delivered"],data["returned"],data["resolved"]),(1,1,2))
