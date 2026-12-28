"""Puts uploaded ebooks into the ebook directory. Files that are already there are never replaced."""

import contextlib
import errno
import logging
import os
import re
import shutil
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ebooks import metadata, scanner
from app.models import EbookFile

logger = logging.getLogger(__name__)

MAX_SIZE = 500 * 1024 * 1024
MAX_NAME = 180  # bytes; file systems allow 255, and a number may be added


class UploadError(Exception):
    """The message is shown to the reader."""

    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def save(db: Session, name: str, content: BinaryIO) -> EbookFile:
    """Stores the file and adds it to the table. The same file is not stored twice."""
    stem, suffix = clean_name(name)
    temporary = None
    try:
        temporary = _copy(content, suffix)
        _check(temporary, suffix)
        digest = scanner.sha256(temporary)
        info = metadata.read(temporary)
        with scanner.files_lock:
            same = db.scalars(select(EbookFile).where(EbookFile.sha256 == digest)).all()
            for file in same:
                if file.location(metadata.ROOT):
                    return file
            path = _free_path(db, stem, suffix)
            temporary.rename(path)
            # A file that had disappeared is back, and keeps its book.
            file = same[0] if same else EbookFile(ignored=False)
            # The temporary name says nothing; an ISBN may be in the real one.
            info.isbn13 = info.isbn13 or metadata.find_isbn(stem)
            scanner.record(file, path.name, path.stat(), digest, info)
            db.add(file)
            db.commit()
            return file
    except OSError as error:
        logger.warning("Cannot store an upload: %s", error)
        if error.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
            message = "The app may not write to the ebook directory. The README explains how to allow it."
        elif error.errno in (errno.ENOSPC, errno.EDQUOT):
            message = "There is not enough space left for this file."
        else:
            message = "The file could not be stored. The log of the app says why."
        raise UploadError(message, 500) from error
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def clean_name(name: str) -> tuple[str, str]:
    """Stem and suffix of a safe file name, without any directory."""
    name = unicodedata.normalize("NFC", re.split(r"[/\\]", name)[-1])
    stem, suffix = os.path.splitext(name)
    suffix = suffix.lower()
    if suffix not in metadata.FORMATS:
        raise UploadError("Please choose an EPUB, PDF, MOBI, AZW or AZW3 file.")
    # Control characters, and what other systems do not allow in names
    stem = "".join(c for c in stem if unicodedata.category(c)[0] != "C")
    stem = re.sub(r'[<>:"|?*]', "_", stem)
    stem = stem.encode()[:MAX_NAME].decode(errors="ignore")
    # Names that start with a dot are hidden and would be skipped by the scan.
    return stem.strip(" .") or "ebook", suffix


def _copy(content: BinaryIO, suffix: str) -> Path:
    """A hidden copy in the directory, which the scan skips until it is complete."""
    handle, name = tempfile.mkstemp(dir=metadata.ROOT, prefix=".upload-", suffix=suffix)
    try:
        with open(handle, "wb") as target:
            shutil.copyfileobj(content, target, 1024 * 1024)
            # Not every file system knows permissions.
            with contextlib.suppress(OSError):
                os.fchmod(target.fileno(), 0o664)
    except BaseException:
        os.unlink(name)
        raise
    return Path(name)


def _check(path: Path, suffix: str) -> None:
    if path.stat().st_size == 0:
        raise UploadError("The file is empty.")
    if suffix == ".epub":
        valid = zipfile.is_zipfile(path)
    elif suffix == ".pdf":
        with path.open("rb") as file:
            valid = b"%PDF-" in file.read(1024)
    else:
        valid = True
    if not valid:
        raise UploadError(f"This is not a valid {suffix[1:].upper()} file, or it is damaged.")


def _free_path(db: Session, stem: str, suffix: str) -> Path:
    number = 1
    while True:
        name = f"{stem}{suffix}" if number == 1 else f"{stem} ({number}){suffix}"
        path = metadata.ROOT / name
        # A missing file keeps its name, as it may come back.
        taken = db.scalar(select(EbookFile.id).where(EbookFile.path == name))
        if not taken and not os.path.lexists(path):
            return path
        number += 1
