"""Build the same Windows x64 portable zip on macOS, Windows, or Linux."""
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "build/windows-input"
OUTPUT = ROOT / "build/Agent-Daily-Tools-Windows-x64.zip"
PYTHON = "python-3.14.10-embed-amd64.zip"
FILES = {
    PYTHON: "90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159",
    "distlib-0.4.0-py2.py3-none-any.whl": "9659f7d87e46584a30b5780e43ac7a2143098441670ff0a49d5f9034c54a6c16",
    "wxpython-4.3.2-cp314-cp314-win_amd64.whl": "03c20c625acd9bc97f1fbe12db8ba74c35a20306c1ae04480d4c4c2af62ca499",
    "numpy-2.5.5-cp314-cp314-win_amd64.whl": "20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710",
}


def fetch(name, digest):
    path = CACHE / name
    if not path.exists():
        if name == PYTHON:
            url = "https://www.python.org/ftp/python/3.14.10/" + name
        else:
            package, version = name.split("-")[:2]
            with urlopen(f"https://pypi.org/pypi/{package}/{version}/json", timeout=30) as response:
                files = json.load(response)["urls"]
            url = next(f["url"] for f in files if f["filename"] == name and f["digests"]["sha256"] == digest)
        with urlopen(url, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Download checksum mismatch: " + name)
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Cache checksum mismatch: " + name)
    return path


def build():
    CACHE.mkdir(parents=True, exist_ok=True)
    archives = [fetch(name, digest) for name, digest in FILES.items()]
    helper = ROOT / "build/windows-core/usage-core.exe"
    notices = helper.with_name("usage-core-LICENSE.txt")
    subprocess.run([sys.executable, str(ROOT / "scripts/build-usage-core.py"), "windows", "amd64",
                    str(helper), str(notices)], check=True)
    temp = OUTPUT.with_suffix(".tmp")
    with ZipFile(temp, "w", compression=ZIP_DEFLATED) as out:
        for path in archives:
            with ZipFile(path) as src:
                if path.name.startswith("distlib-"):
                    launcher = src.read("distlib/w64.exe")
                    payload = io.BytesIO()
                    with ZipFile(payload, "w") as app:
                        app.writestr("__main__.py", """import sys
try:
    from panel import main
    main(smoke="--smoke" in sys.argv)
except Exception as exc:
    if "--smoke" not in sys.argv:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(exc), "Agent Daily Tools", 16)
    raise
""")
                    out.writestr("Agent Daily Tools.exe", launcher + b"#!<launcher_dir>\\runtime\\pythonw.exe\n" + payload.getvalue())
                    out.write(ROOT / "windows/launcher-LICENSE.txt", "licenses/launcher.txt")
                    out.writestr("licenses/distlib.txt", src.read("distlib-0.4.0.dist-info/LICENSE.txt"))
                    continue
                for entry in src.namelist():
                    if entry.endswith("/") or entry == "python314._pth":
                        continue
                    data = src.read(entry)
                    out.writestr("runtime/" + entry, data)
                    # wx uses the standard DLL name. NumPy also ships this redistributable under a hashed name.
                    if entry.startswith("numpy.libs/msvcp140-") and entry.endswith(".dll"):
                        out.writestr("runtime/msvcp140.dll", data)
        out.writestr("runtime/python314._pth", "python314.zip\n.\n")
        for name in ("panel", "usage", "quota", "provider_keys", "launcher", "updater"):
            out.write(ROOT / f"windows/{name}.py", f"runtime/{name}.py")
        icons = ROOT / "shared/tool-icons"
        for icon in sorted((icons / "light").glob("*.png")):
            out.write(icon, f"runtime/tool-icons/{icon.name}")
        out.write(icons / "LobeIcons-LICENSE.txt", "licenses/LobeIcons-LICENSE.txt")
        out.write(helper, "runtime/usage-core.exe")
        out.write(notices, "licenses/usage-core.txt")
        out.write(ROOT / "LICENSE", "licenses/Agent-Daily-Tools.txt")
    with ZipFile(temp) as result:
        if result.testzip():
            raise ValueError("Archive verification failed")
    temp.replace(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
