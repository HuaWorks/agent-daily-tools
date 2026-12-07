"""Identify visible Windows desktop windows by executable, including minimized ones."""
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess

TOOLS = {"Claude Code": ("claude",), "Codex": ("codex",), "DeepSeek Harness": ("deepseek harness", "dsh", "deepseek-harness"), "Cursor": ("cursor",), "Antigravity": ("antigravity",), "ZCode": ("zcode",),
         "VS Code": ("code", "visual studio code")}
u = ctypes.WinDLL("user32", use_last_error=True)
k = ctypes.WinDLL("kernel32", use_last_error=True)
callback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def api(dll, name, restype, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = restype, args
    return fn


enum = api(u, "EnumWindows", w.BOOL, callback, w.LPARAM)
visible = api(u, "IsWindowVisible", w.BOOL, w.HWND)
get_pid = api(u, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
open_process = api(k, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
process_name = api(k, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
close = api(k, "CloseHandle", w.BOOL, w.HANDLE)
iconic = api(u, "IsIconic", w.BOOL, w.HWND)
show = api(u, "ShowWindowAsync", w.BOOL, w.HWND, ctypes.c_int)
focus = api(u, "SetForegroundWindow", w.BOOL, w.HWND)
flash = api(u, "FlashWindow", w.BOOL, w.HWND, w.BOOL)


def restore_panel(title, command):
    find = api(u, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
    # A portable copy may be launched while a pre-rename panel still owns the instance lock.
    hwnd = find(None, title) or find(None, "Agent Daily Tools")
    if not hwnd:
        return
    pid = w.DWORD()
    get_pid(hwnd, ctypes.byref(pid))
    api(u, "AllowSetForegroundWindow", w.BOOL, w.DWORD)(pid.value)
    # Keep native restore for older running builds. A new frame also handles
    # WM_COMMAND on its UI thread to recover the panel's position.
    show(hwnd, 9)  # SW_RESTORE
    focus(hwnd)
    post = api(u, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    # Use an accelerator notification so an open popup menu won't consume it.
    post(hwnd, 0x0111, (1 << 16) | command, 0)


def windows(paths):
    found = {}
    custom = {os.path.normcase(p): name for name, p in paths.items() if name in TOOLS and p}
    @callback
    def visit(hwnd, _):
        if not visible(hwnd):
            return True
        pid = w.DWORD()
        get_pid(hwnd, ctypes.byref(pid))
        handle = open_process(0x1000, False, pid.value)
        if handle:
            try:
                size = w.DWORD(32768)
                buf = ctypes.create_unicode_buffer(size.value)
                if process_name(handle, 0, buf, ctypes.byref(size)):
                    path = Path(buf.value)
                    tool = custom.get(os.path.normcase(str(path))) or next(
                        (name for name, stems in TOOLS.items() if name not in paths and path.stem.lower() in stems), None)
                    if tool:
                        found.setdefault(tool, (hwnd, str(path)))
            finally:
                close(handle)
        return True
    enum(visit, 0)
    return found


def discover(name):
    programs = Path(os.environ["LOCALAPPDATA"]) / "Programs"
    if name == "VS Code":
        for root in (programs, Path(os.environ["ProgramFiles"])):
            code = root / "Microsoft VS Code" / "Code.exe"
            if code.is_file():
                return str(code)
    for stem in TOOLS[name]:
        for folder in (programs / stem, Path(os.environ["ProgramFiles"]) / stem,
                       Path(os.environ["LOCALAPPDATA"]) / stem):
            path = folder / (stem + ".exe")
            if path.is_file():
                return str(path)
    # Start menu shortcuts cover per-user, machine-wide and versioned installations.
    for env in ("APPDATA", "PROGRAMDATA"):
        root = Path(os.environ[env]) / "Microsoft/Windows/Start Menu/Programs"
        for link in root.rglob("*.lnk"):
            if link.stem.lower() in (*TOOLS[name], name.lower()):
                return str(link)
    return None


def start_apps():
    import json
    # AppUserModelIDs also cover Store/MSIX installations without conventional shortcuts.
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
    try:
        raw = subprocess.check_output([str(exe), "-NoProfile", "-NonInteractive", "-Command", command],
                                      creationflags=subprocess.CREATE_NO_WINDOW, timeout=10)
        rows = json.loads(raw)
        return {name: "shell:AppsFolder\\" + row["AppID"] for name, stems in TOOLS.items()
                for row in rows if row["Name"].lower() in (*stems, name.lower())}
    except (ValueError, OSError, subprocess.SubprocessError):
        return {}


def activate(name, paths, apps):
    active = windows(paths).get(name)
    if active:
        hwnd = active[0]
        if iconic(hwnd):
            show(hwnd, 9)
        if not focus(hwnd):
            flash(hwnd, True)
        return True
    target = paths.get(name) or apps.get(name) or discover(name)
    if target and (target.startswith("shell:AppsFolder\\") or Path(target).is_file()):
        os.startfile(target)
        return True
    return False
