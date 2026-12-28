"""Keeps the table of ebook files in step with the mounted directory."""

import hashlib
import logging
import os
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.ebooks import auto_add, metadata
from app.models import EbookFile

logger = logging.getLogger(__name__)

ROOT = metadata.ROOT
INTERVAL_MINUTES = float(os.environ.get("SCAN_INTERVAL_MINUTES") or 60)


@dataclass
class Status:
    running: bool = False
    done: int = 0
    total: int = 0
    finished_at: datetime | None = None
    error: str | None = None
    unreadable: int = 0
    looking_up: bool = False  # after the scan, new files are looked up online
    added: int = 0


status = Status()
_lock = threading.Lock()
# Held while files are compared with the table, so that a scan never sees half an upload.
files_lock = threading.Lock()
_wake = threading.Event()


def start() -> None:
    """Scan now and then regularly, in the background."""
    threading.Thread(target=_run, name="scanner", daemon=True).start()


def request_scan() -> None:
    status.running = True
    _wake.set()


def _run() -> None:
    while True:
        _wake.clear()
        scan()
        # 0 turns the regular scans off.
        _wake.wait(INTERVAL_MINUTES * 60 if INTERVAL_MINUTES > 0 else None)


def scan() -> None:
    with _lock:
        status.running, status.done, status.total = True, 0, 0
        status.unreadable, status.error, status.added = 0, None, 0
        try:
            with SessionLocal(expire_on_commit=False) as db:
                with files_lock:
                    status.error = _scan(db)
                if not status.error:
                    _add_books(db)
        except Exception:
            logger.exception("The scan failed")
            status.error = "The scan failed. The log of the app says why."
        finally:
            status.finished_at = datetime.now(UTC)
            status.running = status.looking_up = False


def _add_books(db: Session) -> None:
    waiting = auto_add.waiting(db)
    status.looking_up, status.done, status.total = True, 0, len(waiting)
    for added in auto_add.run(db, waiting):
        status.done += 1
        status.added += added


def _find_files() -> tuple[dict[str, os.stat_result], bool]:
    """All ebooks by relative path, and whether every directory could be read."""
    found: dict[str, os.stat_result] = {}
    problems: list[OSError] = []
    for directory, subdirectories, names in os.walk(ROOT, onerror=problems.append):
        subdirectories[:] = [name for name in subdirectories if not name.startswith(".")]
        for name in names:
            path = Path(directory, name)
            if name.startswith(".") or path.suffix.lower() not in metadata.FORMATS:
                continue
            relative = str(path.relative_to(ROOT))
            try:
                relative.encode()
                if path.is_symlink() or not path.is_file():
                    continue
                found[relative] = path.stat()
            except (OSError, UnicodeEncodeError) as error:
                logger.warning("Skipping %r: %s", relative, error)
                status.unreadable += 1
    for problem in problems:
        logger.warning("Cannot read a directory: %s", problem)
    return found, not problems


def sha256(path: Path) -> str:
    with path.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def record(
    file: EbookFile, path: str, stat: os.stat_result, digest: str, info: metadata.FileMetadata
) -> None:
    file.path, file.sha256 = path, digest
    file.size, file.modified_ns = stat.st_size, stat.st_mtime_ns
    if file.book_id is None and file.isbn13 != info.isbn13:
        file.auto_checked = False
    file.title, file.authors, file.isbn13 = info.title, info.authors, info.isbn13
    file.missing = False


def _scan(db: Session) -> str | None:
    """Returns a message if something is wrong with the directory."""
    found, complete = _find_files()
    known = {file.path: file for file in db.scalars(select(EbookFile))}
    if not found:
        if not complete:
            return "The ebook directory cannot be read. Nothing was changed."
        if any(not file.missing for file in known.values()):
            return "The ebook directory is empty. Nothing was changed, in case it is not mounted."

    changed = []
    for path, stat in found.items():
        file = known.get(path)
        if file and (file.size, file.modified_ns) == (stat.st_size, stat.st_mtime_ns):
            file.missing = False
        else:
            changed.append(path)
    db.commit()

    status.total = len(changed)
    gone = {file.sha256: file for path, file in known.items() if path not in found}
    for path in sorted(changed):
        try:
            digest = sha256(ROOT / path)
            info = metadata.read(ROOT / path)
        except OSError as error:
            logger.warning("Cannot read %s: %s", path, error)
            status.unreadable += 1
        else:
            # Same content at a new place: the file was renamed or moved.
            file = known.get(path) or gone.pop(digest, None) or EbookFile(ignored=False)
            record(file, path, found[path], digest, info)
            db.add(file)
            db.commit()
        status.done += 1

    # With an unreadable directory, its files are not gone, just not visible.
    if complete:
        for file in known.values():
            if file.path not in found:
                file.missing = True
        db.commit()
    return None
