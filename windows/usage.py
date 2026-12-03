"""Windows adapter for the bundled usage-core executable."""
import json
import os
from pathlib import Path
import subprocess

SERVICES = ("Codex", "Claude", "DeepSeek", "Grok", "MiMo")


def read_report(operation, path, home=None, isolate=False):
    helper = Path(__file__).with_name("usage-core.exe")
    args = [str(helper), "-mode", operation, "-db", str(path)]
    env = os.environ.copy()
    if home is not None:
        args.extend(["-home", str(home)])
    if isolate:
        for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "GROK_HOME", "XDG_DATA_HOME"):
            env.pop(key, None)
    proc = subprocess.run(args, capture_output=True, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raise OSError("无法读取本机用量历史")
    return json.loads(proc.stdout)


def compact(n):
    for scale, suffix in ((1_000_000, "M"), (1000, "K")):
        if n >= scale:
            return f"{n / scale:.2f}".rstrip("0").rstrip(".") + suffix
    return str(n)
