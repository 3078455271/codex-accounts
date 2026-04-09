from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import sys


CRYPTPROTECT_UI_FORBIDDEN = 0x01


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


class DpapiCrypto:
    def __init__(self) -> None:
        self.is_windows = sys.platform.startswith("win")
        if self.is_windows:
            self.crypt32 = ctypes.windll.crypt32
            self.kernel32 = ctypes.windll.kernel32

    def _blob_from_bytes(self, data: bytes) -> tuple[DATA_BLOB, ctypes.Array]:
        buffer = ctypes.create_string_buffer(data)
        blob = DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
        return blob, buffer

    def encrypt_text(self, text: str) -> str:
        raw = (text or "").encode("utf-8")
        if not self.is_windows:
            return "plain:" + base64.b64encode(raw).decode("ascii")

        in_blob, _ = self._blob_from_bytes(raw)
        out_blob = DATA_BLOB()
        ok = self.crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError("DPAPI 加密失败")
        try:
            encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
        finally:
            self.kernel32.LocalFree(out_blob.pbData)

    def decrypt_text(self, value: str) -> str:
        if not value:
            return ""
        if value.startswith("plain:"):
            return base64.b64decode(value[6:]).decode("utf-8")
        if not value.startswith("dpapi:"):
            return value
        if not self.is_windows:
            raise OSError("当前平台不支持 DPAPI 解密")

        raw = base64.b64decode(value[6:])
        in_blob, _ = self._blob_from_bytes(raw)
        out_blob = DATA_BLOB()
        ok = self.crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError("DPAPI 解密失败")
        try:
            decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return decrypted.decode("utf-8")
        finally:
            self.kernel32.LocalFree(out_blob.pbData)
