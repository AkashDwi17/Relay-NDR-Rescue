"""Relay v2 local pilot. Start the mock TMS on 8090 first. Never calls the official TMS."""
import argparse
from datetime import timedelta
import os
from pathlib import Path
import secrets
import sys
import threading
import time

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
BASE = "http://127.0.0.1:8090"
DESK = "http://127.0.0.1:8000"
QUESTION = "Please schedule delivery for a different time later"


def require(ok, message):
    if not ok:
        raise SystemExit("CHECK: " + message)


def mock(client):
    docs = client.get(BASE + "/openapi.json").raise_for_status().json()
    require({"/receipts", "/v1/ndrs", "/v1/shipments/{awb}/{action}"} <= set(docs["paths"]),
            "Port 8090 is not the expected mock TMS.")


def configure():
    values = dotenv_values(".env")
    for name in ["GEMINI_API_KEY", "GEMINI_MODEL", "OPS_TOKEN", "DATA_KEY"]:
        os.environ[name] = os.getenv(name) or values.get(name) or ""
    require(os.environ["GEMINI_API_KEY"] and os.environ["GEMINI_MODEL"], "Set the replacement Gemini key and model in .env first.")
    os.environ.update(TMS_BASE_URL=BASE, DEMO="true", SEED_DEMO="false",
                      LOCAL_REHEARSAL="true", ENABLE_EVAL="true", TMS_API_KEY="",
                      AUTH_HEADER="X-API-Key", AUTH_PREFIX="", DB="pilot_gemini_v2.db",
                      LOOKUP="/v1/shipments/{awb}", PIN="/v1/pincodes/{pin}",
                      FEED="/v1/ndrs?page={page}&limit=50", PILOT_COST_INR="",
                      PYTHON_DOTENV_DISABLED="1")
    for action in ["reattempt","address_update","prepaid","rto","opt_out"]:
        os.environ["WRITE_"+action.upper()]="/v1/shipments/{awb}/{action}"
    require(Path("pilot/ndr_events.jsonl").is_file(), "Missing pilot/ndr_events.jsonl in the project folder.")


def verify(client, url):
    import agent
    # Verify the phrase requires fallback on this installed version before interpreting the answer.
    from unittest.mock import patch
    with patch.object(agent.gemini, "infer", return_value="reattempt") as classifier:
        state = dict(reason="CUSTOMER_NOT_REACHABLE",brand="Wakefit",lang="en",state="Waiting")
        slot_prompt = agent.turn(state, QUESTION, lambda pin: True)
        require(classifier.called and slot_prompt == agent.say(state,"slot"), "Local agent routing changed.")
    key = "rehearsal-"+secrets.token_hex(12)
    headers={"X-API-Key":key}
    rows=client.get(BASE+"/v1/ndrs",headers=headers).raise_for_status().json()["items"]
    awb=next(r["awb"] for r in rows if r["reason_code"]=="CUSTOMER_NOT_REACHABLE")
    start=url+"/api/eval/conversations"
    info=client.post(start,json={"awb":awb,"tms_api_key":key}).raise_for_status().json()
    require(info["messages"][0]["text"], "Missing first message.")
    print("PASS: evaluation conversation opened.")
    target=start+"/"+info["conversation_id"]+"/messages"
    def send(text):
        return client.post(target,json={"text":text}).raise_for_status().json()["messages"]
    def receipts():
        return client.get(BASE+"/receipts",headers=headers).raise_for_status().json()
    reply=send(QUESTION)
    used=any(m["text"]==slot_prompt for m in reply)
    print("PASS: fallback produced a scheduling prompt." if used else "CHECK: Gemini scheduling fallback not verified. Check model, quota and .env.")
    if not used:
        raise SystemExit("Stopped before confirmation. No booking requested.")
    date=agent.today()+timedelta(days=1)
    if date.weekday()==6:
        date+=timedelta(days=1)
    proposal=send(str(date)+" morning")
    require(any(str(date) in m["text"] for m in proposal), "Missing date confirmation.")
    require(receipts()==[], "Unexpected write before confirmation.")
    print("PASS: zero writes before confirmation.")
    require(send("yes"), "No reply after confirmation.")
    send("yes")
    expected=[{"awb":awb,"action":"reattempt","body":{"date":str(date),"slot":"morning"}}]
    require(receipts()==expected, "Missing, incorrect or duplicate booking.")
    print("PASS: exactly one mock booking after two confirmations.")


def run():
    parser=argparse.ArgumentParser()
    parser.add_argument("--serve",action="store_true",help="Start the 2,000-case Gemini desk on port 8000.")
    parser.add_argument("--running",action="store_true",help="Test an existing local rehearsal desk on 8000. Adds one test case.")
    args=parser.parse_args()
    require(not(args.serve and args.running),"Use one mode at a time.")
    with httpx.Client(timeout=30, trust_env=False) as client:
        mock(client)
        print("PASS: local mock TMS on 8090.")
        if args.running:
            require(client.get(DESK+"/health").raise_for_status().json().get("mode")=="rehearsal","Start pilot_check.py --serve first.")
            verify(client,DESK)
            return
        configure()
        import uvicorn
        if args.serve:
            print("Gemini pilot: http://127.0.0.1:8000  |  database: pilot_gemini_v2.db")
            uvicorn.run("main:app",host="127.0.0.1",port=8000,access_log=False)
            return
        # Isolate the test from operations metrics, preserving the test case on disk.
        os.environ.update(DB="pilot_check.db",LOCAL_REHEARSAL="false")
        import main
        from unittest.mock import patch
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
            server=uvicorn.Server(uvicorn.Config(main.app,log_level="error",access_log=False))
            thread=threading.Thread(target=server.run,kwargs={"sockets":[s]},daemon=True)
            thread.start()
            try:
                for _ in range(200):
                    if server.started:break
                    time.sleep(.05)
                require(server.started,"Local test server did not start.")
                # Spy on the real classifier without substituting results or printing inputs.
                with patch.object(main.agent.gemini,"infer",wraps=main.agent.gemini.infer) as live:
                    verify(client,"http://127.0.0.1:"+str(port))
                    require(live.call_count>=1,"Gemini fallback not invoked.")
                    print("PASS: Gemini fallback invoked inside the desk. Results stored in pilot_check.db.")
            finally:
                server.should_exit=True
                thread.join(10)
                main.db.close()


if __name__=="__main__":
    try:run()
    except httpx.HTTPStatusError as e:
        sys.exit(f"HTTP {e.response.status_code} on local port {e.request.url.port}. Verify mock and evaluation settings.")
    except httpx.RequestError:
        sys.exit("Local service unavailable. Start mock_tms on port 8090. For --running also check the desk on port 8000.")
