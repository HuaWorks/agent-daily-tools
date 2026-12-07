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
OUTPUT = ROOT / "build/Perch-Windows-x64.zip"
PYTHON = "python-3.14.10-embed-amd64.zip"
FILES = {
    PYTHON: "90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159",
    "distlib-0.4.0-py2.py3-none-any.whl": "9659f7d87e46584a30b5780e43ac7a2143098441670ff0a49d5f9034c54a6c16",
    "wxpython-4.3.2-cp314-cp314-win_amd64.whl": "03c20c625acd9bc97f1fbe12db8ba74c35a20306c1ae04480d4c4c2af62ca499",
    "numpy-2.5.5-cp314-cp314-win_amd64.whl": "20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710",
    # Bluetooth LE for the desk display (bleak and its WinRT bindings)
    "bleak-3.1.0-py3-none-any.whl": "3cb08e03039f6e477c276252540416b287d4e3de63a86732780ff93a2f6e73ef",
    "typing_extensions-4.16.0-py3-none-any.whl": "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8",
    "winrt_runtime-4.2.1-cp314-cp314-win_amd64.whl": "a098bbf9aa226427213cb65c2271a7973ea6e630acba191cbda5ade48be74caa",
    "winrt_windows_devices_bluetooth-4!10.0.28000.2957-py3-none-any.whl": "e39bcddf747396e2da78cb8c3d00c3e51214e5f1a9dc213fc009434c5264bbea",
    "winrt_windows_devices_bluetooth_advertisement-4!10.0.28000.2957-py3-none-any.whl": "ddf2b1bd17e92a63c892273fceb2a4aba3263123cba7be979b51e93ff7d7e32c",
    "winrt_windows_devices_bluetooth_genericattributeprofile-4!10.0.28000.2957-py3-none-any.whl": "3e95b316a941106fd8193dead1a31e6abf9f118efceb58da2388e943fcf5f6d8",
    "winrt_windows_devices_enumeration-4!10.0.28000.2957-py3-none-any.whl": "0d76f1961bede3dfaf92939ca16edb882daa97bf6481e2dadc8174fec64e7a7e",
    "winrt_windows_devices_radios-4!10.0.28000.2957-py3-none-any.whl": "466c47b468c381192218a6f8744d3f2966b43acd710f004bb8a4b4e4e1bcbf88",
    "winrt_windows_foundation-4!10.0.28000.2957-py3-none-any.whl": "0669de7ce480806a0f9a46d005837799e37f1738911b54c4bc04788b37974e69",
    "winrt_windows_foundation_collections-4!10.0.28000.2957-py3-none-any.whl": "0401c1b6ed512d1fdad8ba1571698e9000ebee6a69781db9a01994ffcc54a503",
    "winrt_windows_storage_streams-4!10.0.28000.2957-py3-none-any.whl": "e113832320f2e7f8b09cedfb400cb7eaf0ac769ad1f2038ddbe88801497916c4",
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
    # Build-time only. The desktop app does not import or ship pefile.
    resource_tool = fetch("pefile-2024.8.26-py3-none-any.whl",
                          "76f8b485dcd3b1bb8166f1128d395fa3d87af26360c2358fb75b80019b957c6f")
    sys.path.insert(0, str(resource_tool))
    import pefile
    from launcher_icon import apply_icon

    brand = ROOT / "shared/brand"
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
                    launcher = apply_icon(src.read("distlib/w64.exe"), (brand / "perch.ico").read_bytes(), pefile)
                    payload = io.BytesIO()
                    with ZipFile(payload, "w") as app:
                        app.writestr("__main__.py", """import sys
try:
    from panel import main
    main(smoke="--smoke" in sys.argv)
except Exception as exc:
    if "--smoke" not in sys.argv:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(exc), "栖台 Perch", 16)
    raise
""")
                    out.writestr("Perch.exe", launcher + b"#!<launcher_dir>\\runtime\\pythonw.exe\n" + payload.getvalue())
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
        for name in ("panel", "usage", "quota", "provider_keys", "launcher", "updater", "display_sync"):
            out.write(ROOT / f"windows/{name}.py", f"runtime/{name}.py")
        out.write(brand / "perch.ico", "runtime/brand/perch.ico")
        icons = ROOT / "shared/tool-icons"
        for icon in sorted((icons / "light").glob("*.png")):
            out.write(icon, f"runtime/tool-icons/{icon.name}")
        for icon in sorted((icons / "dark").glob("*.png")):  # sent to the desk display (black background)
            out.write(icon, f"runtime/tool-icons-dark/{icon.name}")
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
