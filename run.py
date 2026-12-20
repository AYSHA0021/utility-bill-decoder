#!/usr/bin/env python3
"""One command to set up and run everything.

    python run.py          set up (first time only) and open the web app
    python run.py batch    fill output/level1.csv and output/level2.csv from test/bills + test/csv
    python run.py practice rehearse the batch on the 5 training bills (results in practice_output/)
    python run.py zip      build the submission ZIP (adds demo.mp4/.mov/.webm if it is in this folder)
    python run.py key      change the saved API key
    python run.py test     run the offline tests

First run: creates a private virtual environment (.venv), installs the exact
package versions, asks for your Gemini API key once, checks that it works, and
saves it in .env (never included in the submission ZIP).
Only the Python standard library is used until the virtual environment exists.
"""
from __future__ import annotations

import getpass
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"
REQS = ROOT / "requirements.txt"
PLACEHOLDER = "your-api-key-here"
GEMINI_FALLBACKS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def say(msg: str) -> None:
    print(f"\n==> {msg}", flush=True)


def fail(msg: str) -> None:
    print(f"\nERROR: {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


# --------------------------------------------------------------------------- #
# Stage 1 (system Python): virtual environment + packages
# --------------------------------------------------------------------------- #
def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def inside_venv() -> bool:
    try:
        return Path(sys.prefix).resolve() == VENV.resolve()
    except OSError:
        return False


def bootstrap() -> None:
    if sys.version_info < (3, 11):
        fail(f"Python 3.11 or later is needed (you have {sys.version.split()[0]}). "
             "Install it from python.org and run this again.")
    py = venv_python()
    if not py.exists():
        say("First run: creating a private Python environment in .venv (about 10 seconds)")
        venv.create(VENV, with_pip=True, clear=True)
    want = hashlib.sha256(REQS.read_bytes()).hexdigest()
    marker = VENV / ".requirements.sha256"
    if not marker.exists() or marker.read_text().strip() != want:
        say("Installing packages (first run only, 1 to 2 minutes)")
        code = subprocess.call([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(REQS)])
        if code != 0:
            fail("Package installation failed. Check your internet connection and run the command again.")
        marker.write_text(want)
    # Re-run this same script with the environment's Python.
    sys.exit(subprocess.call([str(py), str(Path(__file__).resolve()), *sys.argv[1:]]))


# --------------------------------------------------------------------------- #
# Stage 2 (inside .venv): API key, connection check, commands
# --------------------------------------------------------------------------- #
def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Z_]+)\s*=\s*(.*?)\s*(#.*)?$", line)
            if m:
                values[m.group(1)] = m.group(2)
    return values


def set_env_value(key: str, value: str) -> None:
    if not ENV_FILE.exists():
        ENV_FILE.write_text(ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    text = ENV_FILE.read_text(encoding="utf-8")
    pattern = re.compile(rf"^{key}=.*$", re.MULTILINE)
    text = pattern.sub(f"{key}={value}", text) if pattern.search(text) else text.rstrip() + f"\n{key}={value}\n"
    ENV_FILE.write_text(text, encoding="utf-8")
    os.environ[key] = value


def ask_for_key() -> str:
    print("\nYou need a free Gemini API key (no credit card):")
    print("  1. Open https://aistudio.google.com and sign in with Google")
    print("  2. Click 'Get API key' -> 'Create API key' -> copy it")
    for _ in range(3):
        try:
            key = getpass.getpass("Paste your API key here (it stays hidden) and press Enter: ").strip()
        except (EOFError, KeyboardInterrupt):
            fail("No key entered.")
        if not key:
            key = input("Nothing was received. Paste it again (it will be visible this time): ").strip()
        if len(key) >= 20 and " " not in key:
            return key
        print("That does not look like an API key. Try again.")
    fail("No valid key entered.")
    return ""


def ensure_key(force: bool = False) -> None:
    if not ENV_FILE.exists():
        ENV_FILE.write_text(ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    env = read_env()
    if env.get("MODEL_PROVIDER", "google") == "mock":
        return
    key = env.get("API_KEY", "")
    if force or not key or key == PLACEHOLDER:
        set_env_value("API_KEY", ask_for_key())
        say("Key saved in .env on this computer only (it is never added to the submission ZIP)")


def check_connection() -> None:
    """One tiny request so problems show up now, not in the middle of a run."""
    env = read_env()
    if env.get("MODEL_PROVIDER") == "mock":
        return
    for attempt in range(3):
        env = read_env()
        for k in ("MODEL_PROVIDER", "MODEL_NAME", "API_KEY"):
            if k in env:
                os.environ[k] = env[k]
        # Fresh import so the new values are used.
        for mod in [m for m in list(sys.modules) if m == "app" or m.startswith("app.")]:
            del sys.modules[mod]
        from app import llm
        from app.config import settings

        try:
            settings.check()
        except ValueError as exc:
            fail(f"{exc}\nFix it in the .env file and run again.")
        say(f"Checking the connection to {settings.provider} / {settings.model}")
        object.__setattr__(settings, "max_retries", 1)
        try:
            llm.generate_json("check", "Reply with JSON only.", 'Return exactly {"ok": true}', max_tokens=50)
            print("    Connected.")
            return
        except llm.LLMError as exc:
            msg = str(exc).lower()
            if any(w in msg for w in ("api key", "api_key", "401", "403", "permission_denied", "unauthenticated")):
                print("    The API key was rejected. Let's enter it again.")
                set_env_value("API_KEY", ask_for_key())
                continue
            if settings.provider == "google" and any(w in msg for w in ("404", "not found", "not_found")):
                others = [m for m in GEMINI_FALLBACKS if m != settings.model]
                if others:
                    print(f"    Model '{settings.model}' is not available for this key. Switching to '{others[0]}'.")
                    set_env_value("MODEL_NAME", others[0])
                    continue
            if any(w in msg for w in ("429", "quota", "resource_exhausted", "rate")):
                print("    The free-tier limit is busy right now. Continuing; the app waits and retries automatically.")
                return
            fail(f"Could not reach the model: {exc}\nCheck your internet connection and the .env file.")
    fail("Could not connect after several tries.")


def free_port(start: int = 8000) -> int:
    import socket

    for port in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    fail("No free port between 8000 and 8019. Close other apps and try again.")
    return start


def cmd_web() -> None:
    import uvicorn

    import server

    port = free_port()
    url = f"http://127.0.0.1:{port}"
    say(f"Starting the app at {url}  (press Ctrl+C to stop)")
    threading.Thread(target=lambda: (time.sleep(1.8), webbrowser.open(url)), daemon=True).start()
    uvicorn.run(server.app, host="127.0.0.1", port=port, log_level="warning")


def cmd_batch(practice: bool = False) -> None:
    if practice:
        sys.exit(subprocess.call([sys.executable, str(ROOT / "cli.py"), "run", "--bills", str(ROOT / "samples"),
                                  "--csv", str(ROOT / "practice" / "csv"), "--out", str(ROOT / "practice_output")]))
    bills, csvs = ROOT / "test" / "bills", ROOT / "test" / "csv"
    if not bills.is_dir() or not csvs.is_dir():
        fail("Put the test data here first:\n"
             f"  {bills}   (the bill images)\n"
             f"  {csvs}     (level1.csv and level2.csv)")
    sys.exit(subprocess.call([sys.executable, str(ROOT / "cli.py"), "run",
                              "--bills", str(bills), "--csv", str(csvs), "--out", str(ROOT / "output")]))


def cmd_zip() -> None:
    args = [sys.executable, str(ROOT / "scripts" / "make_submission.py")]
    if (ROOT / "test" / "csv").is_dir():
        args += ["--csv", str(ROOT / "test" / "csv")]
    demo = next((ROOT / f"demo{ext}" for ext in (".mp4", ".mov", ".webm") if (ROOT / f"demo{ext}").exists()), None)
    if demo:
        args += ["--demo", str(demo)]
        size = demo.stat().st_size / 1024 / 1024
        if size > 14:
            print(f"Warning: the demo video is {size:.1f} MB; the whole ZIP must be 15 MB or smaller.")
    sys.exit(subprocess.call(args))


def main() -> None:
    os.chdir(ROOT)
    if not inside_venv():
        bootstrap()
        return
    sys.path.insert(0, str(ROOT))
    command = (sys.argv[1] if len(sys.argv) > 1 else "web").lower()
    if command == "test":
        sys.exit(subprocess.call([sys.executable, "-m", "pytest", "-q", str(ROOT / "tests")]))
    if command == "zip":
        cmd_zip()
    if command not in {"web", "batch", "practice", "key"}:
        fail(f"Unknown command '{command}'. Use: web, batch, practice, zip, key or test.")

    ensure_key(force=command == "key")
    if "--skip-check" not in sys.argv:
        check_connection()
    if command == "key":
        say("Key updated.")
        return
    if command in ("batch", "practice"):
        cmd_batch(practice=command == "practice")
    cmd_web()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
