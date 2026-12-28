"""Adds books for new ebook files whose ISBN leaves no doubt. All others stay in the inbox."""

import logging
import re
from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import covers, library, metadata
from app.metadata.match import Match, SourceError
from app.models import Book, EbookFile
from app.shelf import fold

logger = logging.getLogger(__name__)

# Without a connection there is no point in trying all files.
MAX_FAILURES = 3


def waiting(db: Session) -> list[EbookFile]:
    return list(
        db.scalars(
            select(EbookFile)
            .where(EbookFile.in_inbox, ~EbookFile.auto_checked, EbookFile.isbn13.is_not(None))
            .order_by(EbookFile.path)
        )
    )


def run(db: Session, files: list[EbookFile]) -> Iterator[bool]:
    """Handles one file per step and tells whether it got a book."""
    failures = 0
    for file in files:
        try:
            added = _add(db, file)
        except SourceError:
            # Not marked as checked: the next scan tries again.
            db.rollback()
            failures += 1
            if failures == MAX_FAILURES:
                logger.warning("The book sources do not answer; trying again with the next scan")
                return
            added = False
        except Exception:
            logger.exception("Could not add %s automatically", file.path)
            db.rollback()
            added = False
        yield added


def add_now(db: Session, file: EbookFile) -> None:
    """For a file that was just uploaded. If it gets no book, it stays in the inbox."""
    if file.in_inbox and not file.auto_checked and file.isbn13:
        # Without a connection, the next scan tries again.
        next(run(db, [file]), None)


def _add(db: Session, file: EbookFile) -> bool:
    book = _on_shelf(db, file)
    match = None if book else _find(file)
    cover = library.fetch_cover(match, file) if match else None

    # The search takes a while; the reader may have decided in the meantime.
    db.refresh(file, with_for_update=True)
    if not file.in_inbox or file.auto_checked:
        db.rollback()
        covers.delete(cover)
        return False
    if match and not (book := _on_shelf(db, file)):
        book = Book(authors=[], owned_print=False, cover_path=cover)
        library.apply_match(book, match)
        db.add(book)
    if book:
        file.link(book)
    file.auto_checked = True
    db.commit()
    return book is not None


def _on_shelf(db: Session, file: EbookFile) -> Book | None:
    return db.scalar(select(Book).where(Book.isbn13 == file.isbn13))


def _find(file: EbookFile) -> Match | None:
    result = metadata.search(file.isbn13, "en")
    found = [match for match in result.matches if match.isbn13 == file.isbn13]
    if not found and result.failed:
        raise SourceError(", ".join(result.failed))
    if len(found) != 1 or not _same_title(file, found[0]):
        return None
    match = metadata.get(found[0].source, found[0].source_id, "en")
    if match:
        # An edition can have several ISBNs; keep the one of the file.
        match.isbn13 = file.isbn13
    return match


def _same_title(file: EbookFile, match: Match) -> bool:
    """Files sometimes carry the ISBN of another book. Subtitles may be missing on one side."""
    if not file.title:
        return True
    ours = set(re.findall(r"\w+", fold(file.title)))
    theirs = set(re.findall(r"\w+", fold(f"{match.title} {match.subtitle or ''}")))
    main = set(re.findall(r"\w+", fold(match.title)))
    return bool(ours and main) and (ours <= theirs or main <= ours)
