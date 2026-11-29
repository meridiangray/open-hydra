"""secrets.py — API keys for this machine, kept outside every archive and every config file (CK1).

    get(name)    the value: Windows Credential Manager (`Hydra:<name>`) first, then the environment variable of that name
    has(name)    whether a value exists, without returning it
    valid(name) / can_store()    a well-formed name; whether set/unset work on this system
    set(name, value) / unset(name)    Credential Manager only (Windows); elsewhere they raise SecretsError

A value is never logged, never put in an exception message, and never sent to the browser: callers outside this
module ask `has`. On other systems only the environment is read.
"""
from __future__ import annotations

import os
import re
import sys

PREFIX = "Hydra:"
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_TYPE_GENERIC = 1
_PERSIST_LOCAL_MACHINE = 2
_NOT_FOUND = 1168


class SecretsError(RuntimeError):
    pass


def _check(name) -> str:
    if not isinstance(name, str) or not _NAME.match(name):
        raise SecretsError("A key name is letters, digits and underscores.")
    return name


def valid(name) -> bool:
    """Whether `name` can name a key (letters, digits and underscores)."""
    return isinstance(name, str) and bool(_NAME.match(name))


def can_store() -> bool:
    """Whether `set` and `unset` work here (Credential Manager); elsewhere a key is an environment variable."""
    return _win()


def _win() -> bool:
    return sys.platform == "win32"


# --- the Windows backend: four small functions, replaced by a fake in tests ---------------------------------------
def _cred_read(target: str):
    import ctypes
    from ctypes import wintypes

    class CRED(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    ptr = ctypes.POINTER(CRED)()
    adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CRED))]
    if not adv.CredReadW(target, _TYPE_GENERIC, 0, ctypes.byref(ptr)):
        return None
    try:
        c = ptr.contents
        return ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le") if c.CredentialBlobSize else ""
    finally:
        adv.CredFree(ptr)


def _cred_write(target: str, value: str) -> None:
    import ctypes
    from ctypes import wintypes

    class CRED(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]
    blob = value.encode("utf-16-le")
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    cred = CRED()
    cred.Type, cred.TargetName, cred.Persist = _TYPE_GENERIC, target, _PERSIST_LOCAL_MACHINE
    cred.CredentialBlobSize, cred.CredentialBlob, cred.UserName = len(blob), buf, "hydra"
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    adv.CredWriteW.argtypes = [ctypes.POINTER(CRED), wintypes.DWORD]
    if not adv.CredWriteW(ctypes.byref(cred), 0):
        raise SecretsError("Windows would not store the key.")


def _cred_delete(target: str) -> bool:
    import ctypes
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    if adv.CredDeleteW(target, _TYPE_GENERIC, 0):
        return True
    if ctypes.get_last_error() == _NOT_FOUND:
        return False
    raise SecretsError("Windows would not remove the key.")


# --- the public four -----------------------------------------------------------------------------------------------
def get(name: str) -> str | None:
    _check(name)
    if _win():
        try:
            got = _cred_read(PREFIX + name)
        except (OSError, AttributeError):
            got = None
        if got:
            return got
    return os.environ.get(name) or None


def has(name: str) -> bool:
    try:
        return bool(get(name))
    except SecretsError:
        return False


def set(name: str, value: str) -> None:                 # noqa: A001 — the module's own verb
    _check(name)
    if not _win():
        raise SecretsError("Keys are stored in Windows Credential Manager; set the environment variable here instead.")
    if not isinstance(value, str) or not value.strip():
        raise SecretsError("A key is not empty.")
    _cred_write(PREFIX + name, value.strip())


def unset(name: str) -> bool:
    _check(name)
    if not _win():
        raise SecretsError("Keys are stored in Windows Credential Manager; unset the environment variable here instead.")
    return _cred_delete(PREFIX + name)
