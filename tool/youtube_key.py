"""Read the current user's Windows PowerShell ConvertFrom-SecureString blob."""

import ctypes
import os
from ctypes import wintypes
from pathlib import Path


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("ptr", ctypes.c_void_p)]


def api_key():
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if key:
        return key
    path = Path(os.environ["LOCALAPPDATA"]) / "LSI-YouTube.dpapi"
    raw = bytes.fromhex(path.read_text("ascii"))
    buf = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.addressof(buf))
    result = Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)
    ):
        raise RuntimeError("Cannot decrypt saved YouTube key for this Windows account")
    try:
        return ctypes.string_at(result.ptr, result.size).decode("utf-16-le").strip()
    finally:
        ctypes.memset(result.ptr, 0, result.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.ptr))
