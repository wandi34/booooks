"""Cover images, stored as files in COVER_DIR."""

import logging
import os
import uuid
from pathlib import Path

import httpx

from app.metadata import web

logger = logging.getLogger(__name__)

COVER_DIR = Path(os.environ.get("COVER_DIR", "/data/covers"))
MAX_BYTES = 10 * 1024 * 1024
_SIGNATURES = {b"\xff\xd8\xff": ".jpg", b"\x89PNG\r\n\x1a\n": ".png"}


def download(url: str) -> str | None:
    """Store the image and return its file name, or None if that failed."""
    try:
        data = bytearray()
        with web.client.stream("GET", url) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    raise ValueError("The image is too large.")
    except (httpx.HTTPError, ValueError):
        logger.warning("Could not download the cover %s", url, exc_info=True)
        return None
    return store(bytes(data))


def store(data: bytes) -> str | None:
    """Store the image and return its file name, or None if that failed."""
    suffix = next((s for start, s in _SIGNATURES.items() if data.startswith(start)), None)
    if suffix is None:
        logger.warning("A cover is not a JPEG or PNG image")
        return None
    name = uuid.uuid4().hex + suffix
    try:
        (COVER_DIR / name).write_bytes(data)
    except OSError:
        logger.warning("Could not store a cover", exc_info=True)
        return None
    return name


def delete(name: str | None) -> None:
    if name:
        try:
            (COVER_DIR / name).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not delete the cover %s", name, exc_info=True)
