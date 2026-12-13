"""Upload validation: file type detection, size limits and friendly errors."""

from __future__ import annotations

import hashlib

ULOG_MAGIC = b"ULog\x01\x12\x35"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # mirrors server.maxUploadSize in .streamlit/config.toml
GZIP_MAGIC = b"\x1f\x8b"


class LogValidationError(ValueError):
    """Raised when an uploaded file cannot be accepted. Message is user-facing."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def detect_format(filename: str, data: bytes) -> str:
    """Return ``"ulog"`` or ``"csv"`` or raise :class:`LogValidationError`.

    Detection uses the file content, not only the extension: a ``.ulg`` must start with
    the ULog magic bytes; a CSV must decode as text and contain a delimiter.
    """
    if not data:
        raise LogValidationError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise LogValidationError(
            f"The file is {len(data) / 1e6:.1f} MB; the limit is {MAX_UPLOAD_BYTES / 1e6:.0f} MB.")
    name = filename.lower()
    if data.startswith(ULOG_MAGIC):
        return "ulog"
    if name.endswith(".ulg"):
        raise LogValidationError(
            "The file has a .ulg extension but does not start with the ULog header "
            "(magic bytes 'ULog\\x01\\x12\\x35'). It may be corrupted or not a PX4 log.")
    if name.endswith(".csv.gz") or (data.startswith(GZIP_MAGIC) and name.endswith(".gz")):
        return "csv"
    if name.endswith((".csv", ".txt")):
        head = data[:4096]
        if b"\x00" in head:
            raise LogValidationError("The CSV file contains binary data and cannot be read as text.")
        try:
            text = head.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = head.decode("latin-1")
            except UnicodeDecodeError as exc:  # pragma: no cover - latin-1 decodes everything
                raise LogValidationError("The CSV file is not valid text.") from exc
        if not any(d in text for d in (",", ";", "\t")):
            raise LogValidationError("No column delimiter (comma, semicolon or tab) found in the CSV header.")
        return "csv"
    raise LogValidationError(
        "Unsupported file type. Supported formats: PX4 ULog (.ulg) and CSV telemetry (.csv, .csv.gz). "
        "DJI and ArduPilot logs are not supported.")
