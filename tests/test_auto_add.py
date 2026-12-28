import pytest
from sqlalchemy import select

from app import covers
from app.ebooks import auto_add, scanner
from app.models import Book, EbookFile
from tests.test_add import DNB, OL, fixture, search_response
from tests.test_ebooks import JPEG, make_epub, root, scan  # noqa: F401

ISBN = "9783453315945"
TITLE = "Die linke Hand der Dunkelheit"


@pytest.fixture
def known(online):
    """The DNB knows the book, Open Library answers without a result."""
    online[f"{OL}/search.json"] = search_response()
    online[DNB] = fixture("dnb_isbn.xml")
    return online


def books(db):
    db.expire_all()
    return db.scalars(select(Book)).all()


def test_clear_match_is_added(logged_in, root, db, known):  # noqa: F811
    make_epub(root / "a.epub", title=TITLE + ": Roman")
    file = scan(db)["a.epub"]
    [book] = books(db)
    assert (book.title, book.isbn13, book.publisher) == (TITLE, ISBN, "Heyne")
    assert file.book_id == book.id
    assert (covers.COVER_DIR / book.cover_path).read_bytes() == JPEG
    assert "1 ebook was added automatically" in logged_in.get("/inbox").text
    assert "waiting in the inbox" not in logged_in.get("/?show=ebook").text


@pytest.mark.parametrize("undo", ["/books/{book}/delete", "/files/{file}/unlink"])
def test_undoing_is_respected(logged_in, root, db, known, undo):  # noqa: F811
    make_epub(root / "a.epub", title=TITLE)
    file = scan(db)["a.epub"]
    logged_in.post(undo.format(book=file.book_id, file=file.id))
    left = len(books(db))
    assert scan(db)["a.epub"].in_inbox
    assert len(books(db)) == left
    assert "1 new ebook is waiting in the inbox" in logged_in.get("/?show=ebook").text


def test_doubtful_files_stay_in_the_inbox(root, db, known):  # noqa: F811
    make_epub(root / "other title.epub", title="Kochen für Anfänger")
    make_epub(root / "no isbn.epub", title=TITLE, identifier="x")
    make_epub(root / "unknown.epub", title=TITLE, identifier="9780441478125")
    assert all(file.in_inbox for file in scan(db).values())
    assert books(db) == []


def test_second_format_joins_the_book(root, db, known):  # noqa: F811
    make_epub(root / "a.epub", title=TITLE)
    scan(db)
    (root / f"b {ISBN}.mobi").write_bytes(b"x")
    files = scan(db)
    [book] = books(db)
    assert {file.book_id for file in files.values()} == {book.id}


def test_no_connection_is_tried_again(root, db, online):  # noqa: F811
    for number in range(auto_add.MAX_FAILURES + 2):
        make_epub(root / f"{number}.epub", title=TITLE)
    assert not any(file.auto_checked for file in scan(db).values())
    assert scanner.status.done == auto_add.MAX_FAILURES - 1

    online[f"{OL}/search.json"] = search_response()
    online[DNB] = fixture("dnb_isbn.xml")
    files = scan(db)
    assert len(books(db)) == 1 and not any(file.in_inbox for file in files.values())


def test_decision_during_the_search_wins(root, db, known, monkeypatch):  # noqa: F811
    make_epub(root / "a.epub", title=TITLE)
    find = auto_add._find

    def slow_find(file):
        db.expire_all()
        db.scalar(select(EbookFile)).ignored = True
        db.commit()
        return find(file)

    monkeypatch.setattr(auto_add, "_find", slow_find)
    assert scan(db)["a.epub"].ignored
    assert books(db) == []
    assert list(covers.COVER_DIR.iterdir()) == []


def test_changed_isbn_is_checked_again(root, db, known):  # noqa: F811
    path = make_epub(root / "a.epub", title=TITLE, identifier="9780441478125")
    assert scan(db)["a.epub"].auto_checked
    make_epub(path, title=TITLE + " ")
    assert scan(db)["a.epub"].book_id

