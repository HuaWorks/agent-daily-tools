"""Store panel-entered provider keys in Windows Credential Manager."""
import ctypes
from ctypes import wintypes

PROVIDERS = {"DeepSeek": "DEEPSEEK_API_KEY", "MiMo": "MIMO_API_KEY",
             "智谱 GLM Coding Plan": "ZHIPU_API_KEY"}


class Credential(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


def target(name):
    return "Agent Daily Tools/" + PROVIDERS[name]


def load(name):
    return load_target(target(name))


def load_target(name):
    """Read a generic credential for the current user; None when it does not exist."""
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    entry = ctypes.POINTER(Credential)()
    api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(type(entry))]
    api.CredFree.argtypes = [ctypes.c_void_p]
    if not api.CredReadW(name, 1, 0, ctypes.byref(entry)):
        error = ctypes.get_last_error()
        if error == 1168:  # ERROR_NOT_FOUND
            return None
        raise ctypes.WinError(error)
    try:
        return ctypes.string_at(entry.contents.CredentialBlob, entry.contents.CredentialBlobSize).decode("utf-8")
    finally:
        api.CredFree(entry)


def save(name, key):
    data = key.encode("utf-8")
    if not data or len(data) > 2560 or any(c.isspace() for c in key) or (name == "MiMo" and not key.startswith("tp-")):
        raise ValueError("请输入有效的官方 API Key")
    save_target(target(name), name, key)


def save_target(name, user, value):
    """Write a generic credential for the current user."""
    data = value.encode("utf-8")
    entry = Credential()
    entry.Type = 1  # CRED_TYPE_GENERIC
    entry.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE, scoped to the current user
    entry.TargetName = name
    entry.UserName = user
    entry.CredentialBlobSize = len(data)
    entry.CredentialBlob = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.CredWriteW.argtypes = [ctypes.POINTER(Credential), wintypes.DWORD]
    if not api.CredWriteW(ctypes.byref(entry), 0):
        raise ctypes.WinError(ctypes.get_last_error())
