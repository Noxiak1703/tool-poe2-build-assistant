"""Stores the OpenCode API key encrypted for this Windows user (DPAPI).

The key is entered in the browser UI (Settings) and saved to a local file next to
config.toml. The file only holds a base64 DPAPI blob: Windows can only decrypt it
as the same user on this PC, so the key is never stored as plain text and the file
is useless anywhere else. The file name is in .gitignore like config.toml itself.

Without Windows (tests on Linux) there is no DPAPI; saving a key then raises, and
loading one returns None. The chat works there only with OPENCODE_API_KEY set.
"""
import base64
import ctypes
import os
import sys
from ctypes import wintypes


class SecretStoreError(RuntimeError):
    pass


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _protect(data: bytes) -> bytes:
    if sys.platform != "win32":
        raise SecretStoreError("The API key can only be saved on Windows (DPAPI).")
    crypt32 = ctypes.windll.crypt32
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    inp = _Blob(len(data), buf)
    out = _Blob()
    if not crypt32.CryptProtectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        raise SecretStoreError(f"Windows could not encrypt the API key (error {ctypes.get_last_error()}).")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _unprotect(blob: bytes) -> bytes:
    if sys.platform != "win32":
        raise SecretStoreError("The saved API key can only be read on Windows (DPAPI).")
    crypt32 = ctypes.windll.crypt32
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    inp = _Blob(len(blob), buf)
    out = _Blob()
    if not crypt32.CryptUnprotectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        raise SecretStoreError(f"Windows could not decrypt the saved API key (error {ctypes.get_last_error()}).")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def save_secret(path: str, value: str) -> None:
    """Encrypts and writes a secret string (base64 DPAPI blob, one line)."""
    blob = _protect(value.encode("utf-8"))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="ascii") as f:
        f.write(base64.b64encode(blob).decode("ascii"))
    os.replace(tmp, path)


def load_secret(path: str) -> str | None:
    """The saved secret, or None when there is none or it cannot be read on this PC/user."""
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="ascii") as f:
            blob = base64.b64decode(f.read().strip())
        return _unprotect(blob).decode("utf-8")
    except Exception:
        return None


def save_api_key(path: str, key: str) -> None:
    save_secret(path, key)


def load_api_key(path: str) -> str | None:
    return load_secret(path)


def clear_api_key(path: str) -> None:
    if path and os.path.isfile(path):
        os.remove(path)
