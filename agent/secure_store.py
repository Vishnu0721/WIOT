"""Storage for the device token.

On Windows the token is encrypted with DPAPI (CryptProtectData) via ctypes,
so it is bound to the current user account and is not readable as plain text
on disk. This uses only the standard library, which keeps the agent
PyInstaller-friendly — no extra runtime dependency to bundle.

On Linux/macOS DPAPI does not exist. The token is written with owner-only
(0600) permissions instead, and `is_encrypted()` reports False so the UI can
state the weaker guarantee rather than implying encryption at rest.
"""

import ctypes
import platform

from device_identity import DATA_DIR

TOKEN_PATH = DATA_DIR / "device_token.bin"
_IS_WINDOWS = platform.system() == "Windows"

if _IS_WINDOWS:
    # ctypes.wintypes only makes sense on Windows; importing it elsewhere is
    # unnecessary and not guaranteed to work on every Python build.
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        @classmethod
        def from_bytes(cls, data: bytes) -> "_DataBlob":
            buf = ctypes.create_string_buffer(data, len(data))
            return cls(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

        def to_bytes(self) -> bytes:
            return ctypes.string_at(self.pbData, self.cbData)

    def _dpapi(func_name: str, data: bytes) -> bytes:
        crypt32 = ctypes.WinDLL("crypt32.dll")
        kernel32 = ctypes.WinDLL("kernel32.dll")

        func = getattr(crypt32, func_name)
        func.restype = wintypes.BOOL

        blob_in = _DataBlob.from_bytes(data)
        blob_out = _DataBlob()
        description = ctypes.c_wchar_p()

        if func_name == "CryptProtectData":
            ok = func(ctypes.byref(blob_in), "wIoT device token", None, None, None, 0,
                      ctypes.byref(blob_out))
        else:
            ok = func(ctypes.byref(blob_in), ctypes.byref(description), None, None, None, 0,
                      ctypes.byref(blob_out))

        if not ok:
            raise OSError(f"{func_name} failed (error {ctypes.get_last_error()})")

        try:
            return blob_out.to_bytes()
        finally:
            kernel32.LocalFree(blob_out.pbData)


def is_encrypted() -> bool:
    """True when the token at rest is protected by the OS keystore."""
    return _IS_WINDOWS


def save_token(token: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    raw = token.encode("utf-8")

    if _IS_WINDOWS:
        TOKEN_PATH.write_bytes(_dpapi("CryptProtectData", raw))
        return

    # Create with 0600 before writing so the secret is never briefly readable
    # by other users on a multi-user Linux host.
    TOKEN_PATH.touch(mode=0o600, exist_ok=True)
    TOKEN_PATH.chmod(0o600)
    TOKEN_PATH.write_bytes(raw)


def load_token() -> str:
    """Return the stored token, or "" if none has been saved."""
    try:
        payload = TOKEN_PATH.read_bytes()
    except (FileNotFoundError, OSError):
        return ""

    if not payload:
        return ""
    if not _IS_WINDOWS:
        return payload.decode("utf-8", errors="replace")

    try:
        return _dpapi("CryptUnprotectData", payload).decode("utf-8")
    except OSError:
        # Written by a different user account, or the file is corrupt.
        return ""


def clear_token() -> None:
    TOKEN_PATH.unlink(missing_ok=True)
