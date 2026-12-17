from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import sys


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def protect_secret(plaintext: str) -> str:
    """Encrypt a secret string using Windows DPAPI (CurrentUser scope).

    Returns a base64-encoded ciphertext prefixed with 'dpapi:'.
    """
    if not plaintext:
        return ""
    if sys.platform != "win32":
        raise RuntimeError("DPAPI secret encryption is only supported on Windows.")

    raw = plaintext.encode("utf-8")
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), buf)
    out_blob = _DATA_BLOB()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "MusicBoxSecret",
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError(f"CryptProtectData failed with error {ctypes.GetLastError()}")

    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def unprotect_secret(ciphertext: str) -> str:
    """Decrypt a 'dpapi:'-prefixed secret string encrypted via protect_secret."""
    if not ciphertext:
        return ""
    if not ciphertext.startswith("dpapi:"):
        raise ValueError("Invalid DPAPI secret format.")
    if sys.platform != "win32":
        raise RuntimeError("DPAPI secret decryption is only supported on Windows.")

    encrypted = base64.b64decode(ciphertext[len("dpapi:") :])
    buf = ctypes.create_string_buffer(encrypted, len(encrypted))
    in_blob = _DATA_BLOB(len(encrypted), buf)
    out_blob = _DATA_BLOB()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError(f"CryptUnprotectData failed with error {ctypes.GetLastError()}")

    try:
        raw = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return raw.decode("utf-8")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def mask_secret(plaintext: str) -> str:
    """Return a safe masked preview of an API key for UI display."""
    if not plaintext:
        return ""
    if len(plaintext) <= 8:
        return "*" * len(plaintext)
    return f"{plaintext[:4]}****{plaintext[-4:]}"
