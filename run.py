"""Development launcher. Local rehearsal runs both services with test-only settings."""

import os, sys, subprocess, time, webbrowser
from pathlib import Path
import httpx
from dotenv import dotenv_values


def launch(module, port, env):
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            module + ":app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-access-log",
        ],
        env=env,
    )


def ready(proc, url):
    for _ in range(600):
        if proc.poll() is not None:
            raise SystemExit("Server could not start. Check port and settings.")
        try:
            with httpx.Client(timeout=1, trust_env=False) as cl:
                if cl.get(url).status_code == 200:
                    return
        except httpx.HTTPError:
            pass
        time.sleep(0.15)
    raise SystemExit("Startup timed out")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "demo"
    if mode == "check":
        for command in [["-m", "unittest", "-v"], ["smoke.py"], ["evaluate.py"]]:
            if (
                command[0] == "evaluate.py"
                and not Path("pilot/sample_conversations.jsonl").exists()
            ):
                print("Pilot files absent. Skipping offline dataset.")
                continue
            subprocess.run([sys.executable, *command], check=True)
        return
    if mode == "probe":
        subprocess.run([sys.executable, "probe.py"], check=True)
        return
    if mode not in ("demo", "pilot", "configured"):
        raise SystemExit("Options: demo, check, pilot, configured, probe")
    env = os.environ.copy()
    procs = []
    try:
        if mode != "configured":
            env.update(
                DEMO="true",
                DB="desk.db",
                OPS_TOKEN="",
                DATA_KEY="",
                SEED_DEMO="true",
                ENABLE_EVAL="false",
                TMS_API_KEY="",
                GEMINI_API_KEY="",
                PILOT_COST_INR="",
                REMINDER_SECONDS="1800",
                PYTHON_DOTENV_DISABLED="1",
            )
        if mode == "pilot":
            if not Path("pilot/ndr_events.jsonl").exists():
                raise SystemExit("Missing pilot/ndr_events.jsonl")
            for k in list(env):
                if k.lower().endswith("_proxy"):
                    env.pop(k)
            env.update({k: v or "" for k, v in dotenv_values(".env.example").items()})
            env.update(
                DB="rehearsal.db",
                SEED_DEMO="false",
                ENABLE_EVAL="true",
                LOCAL_REHEARSAL="true",
                DROP_FIRST="true",
            )
            procs.append(launch("mock_tms", 8090, env))
            ready(procs[-1], "http://127.0.0.1:8090/openapi.json")
        procs.append(launch("main", 8000, env))
        ready(procs[-1], "http://127.0.0.1:8000/health")
        print("Open http://127.0.0.1:8000   |   Ctrl+C to exit", flush=True)
        if not os.getenv("NO_BROWSER"):
            webbrowser.open("http://127.0.0.1:8000")
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
            proc.wait()


if __name__ == "__main__":
    main()
