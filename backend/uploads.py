"""Helpers for bounding memory use when handling uploaded files."""
from __future__ import annotations

from fastapi import UploadFile


class UploadTooLarge(ValueError):
    """Raised when a streamed upload exceeds its configured byte limit."""


async def read_limited(file: UploadFile, max_bytes: int) -> bytes:
    """Read at most ``max_bytes + 1`` so oversized files are rejected without buffering them fully."""
    data = bytearray()
    while len(data) <= max_bytes:
        chunk = await file.read(min(1024 * 1024, max_bytes + 1 - len(data)))
        if not chunk:
            break
        data.extend(chunk)
    if len(data) > max_bytes:
        raise UploadTooLarge
    return bytes(data)
