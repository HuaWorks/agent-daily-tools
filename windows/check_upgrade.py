"""Exercise the installed x64 DLL, signed appcast and real Inno in a disposable CI profile."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import threading
import time

from installer import build_setup, sign_setup, signing_tool, write_feed


def check():
    tool = signing_tool()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        key = root / "test.key"
        subprocess.run([tool, "generate-key", "--file", key], check=True, stdout=subprocess.DEVNULL)
        info = subprocess.check_output([tool, "public-key", "-f", key], text=True)
        public = re.search(r"Public key: (\S+)", info)[1]
        assets = root / "assets"
        first = build_setup("0.0.1", public, assets)
        second = build_setup("0.0.2", public, assets)
        signature = sign_setup("0.0.2", second, key, public)
        install = root / "Installed Agent Daily Tools"
        flags = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
        subprocess.run([first, *flags, f"/DIR={install}"], check=True, timeout=120)
        runtime = install / "runtime"
        config = runtime / "installed-update.json"
        assert json.loads(config.read_bytes()) == {"version":"0.0.1","public_key":public}
        data = Path(os.environ["LOCALAPPDATA"]) / "Agent Daily Tools"
        data.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(data / "usage.sqlite3") as db:
            db.execute("CREATE TABLE upgrade_fixture (value INTEGER)")
            db.execute("INSERT INTO upgrade_fixture VALUES(1729)")
        db.close()
        prefs = data / "panel.json"
        prefs.write_text('{"automaticUpdates":false,"collapsed":true}')
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=assets))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        # Use the native noninteractive check in the test driver to accept the update.
        # The product's manual menu uses the normal confirmation UI.
        driver = """
import ctypes, json, sys, threading
from pathlib import Path
from updater import Updater
runtime = Path(sys.executable).parent
ready, error = threading.Event(), threading.Event()
u = Updater(runtime, json.loads((runtime / "installed-update.json").read_bytes()), ready.set, lambda: True, False, sys.argv[1])
cb = ctypes.CFUNCTYPE(None)(error.set)
on_error = u.dll.win_sparkle_set_error_callback
on_error.argtypes, on_error.restype = [type(cb)], None
on_error(cb)
start = u.dll.win_sparkle_check_update_with_ui_and_install
start.argtypes, start.restype = [], None
start()
try:
    for _ in range(1200):
        if ready.wait(0.1) or error.is_set():
            break
    assert (error.is_set(), ready.is_set()) == (sys.argv[2]=='invalid', sys.argv[2]=='valid'), 'unexpected update outcome'
finally:
    u.close()
"""
        # WinSparkle launches Setup asynchronously. Its version file can appear
        # while Inno is still replacing the rest of the installed runtime.
        install_log = root / "upgrade.log"
        upgrade_args = subprocess.list2cmdline([*flags, f"/LOG={install_log}"])
        try:
            # A valid signature for different bytes must never launch Setup.
            bad = subprocess.check_output([tool, "sign", "-f", key, first], text=True).strip()
            for outcome, sig in (("invalid", bad), ("valid", signature)):
                write_feed("0.0.2", second, sig, url, upgrade_args)
                subprocess.run([runtime / "python.exe", "-c", driver, url + "/windows-appcast.xml", outcome],
                               check=True, timeout=150)
                if outcome == "invalid":
                    assert json.loads(config.read_bytes())["version"] == "0.0.1"
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if install_log.exists() and "Log closed." in install_log.read_text(encoding="utf-8-sig", errors="replace"):
                    break
                time.sleep(1)
            else:
                raise RuntimeError("WinSparkle did not finish running the new installer")
            assert json.loads(config.read_bytes()) == {"version":"0.0.2","public_key":public}
            assert json.loads(prefs.read_bytes()) == {"automaticUpdates":False,"collapsed":True}
            with sqlite3.connect(data / "usage.sqlite3") as db:
                assert db.execute("SELECT value FROM upgrade_fixture").fetchone() == (1729,)
            db.close()
            subprocess.run([install / "Agent Daily Tools.exe", "--smoke"], check=True, timeout=60)
        finally:
            server.shutdown()
            server.server_close()
        print("WinSparkle rejected a mismatched signature and installed 0.0.2 over 0.0.1; history and settings survived.")


if __name__ == "__main__":
    check()
