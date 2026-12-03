"""Inno installs carry an authenticated Windows update channel next to the runtime."""
import ctypes
import json
from pathlib import Path


RELEASES = "https://github.com/HuaWorks/agent-daily-tools/releases/latest"
FEED = RELEASES + "/download/windows-appcast.xml"


class Updater:
    def __init__(self, runtime, details, on_shutdown, can_shutdown, automatic, feed=FEED):
        # The WinSparkle API and callbacks use cdecl; callbacks can run on its worker thread.
        self.dll = ctypes.CDLL(str(Path(runtime).resolve() / "WinSparkle.dll"))
        string = ctypes.c_char_p
        wide = ctypes.c_wchar_p
        integer = ctypes.c_int
        can_quit = ctypes.CFUNCTYPE(integer)
        quit_app = ctypes.CFUNCTYPE(None)
        self.callbacks = (can_quit(can_shutdown), quit_app(on_shutdown))

        def bind(name, result, *args):
            fn = getattr(self.dll, "win_sparkle_" + name)
            fn.argtypes, fn.restype = args, result
            return fn

        bind("set_app_details", None, wide, wide, wide)("HuaWorks", "Agent Daily Tools", details["version"])
        bind("set_appcast_url", None, string)(feed.encode("ascii"))
        if not bind("set_eddsa_public_key", integer, string)(details["public_key"].encode("ascii")):
            raise ValueError("Windows 更新公钥无效")
        bind("set_can_shutdown_callback", None, can_quit)(self.callbacks[0])
        bind("set_shutdown_request_callback", None, quit_app)(self.callbacks[1])
        self.set_automatic = bind("set_automatic_check_for_updates", None, integer)
        self.check = bind("check_update_with_ui", None)
        self.close = bind("cleanup", None)
        self.set_automatic(automatic)
        bind("init", None)()


def installed_updater(on_shutdown, can_shutdown, automatic):
    runtime = Path(__file__).resolve().parent
    config = runtime / "installed-update.json"
    if not config.exists():
        return None
    details = json.loads(config.read_bytes())
    return Updater(runtime, details, on_shutdown, can_shutdown, automatic)
