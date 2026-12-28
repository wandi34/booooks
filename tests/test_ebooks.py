import os
import shutil
import zipfile

import pytest
from pypdf import PdfWriter
from sqlalchemy import select

from app import covers
from app.ebooks import metadata, scanner
from app.models import Book, EbookFile
from tests.test_add import LEFT_HAND, sources  # noqa: F401

JPEG = b"\xff\xd8\xff\xe0 embedded cover"
CONTAINER = """<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>
<rootfile full-path="OEBPS/content.opf"/></rootfiles></container>"""
OPF = """<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:opf="http://www.idpf.org/2007/opf"><metadata>
<dc:title>{title}</dc:title>
<dc:creator id="a">Ursula K. Le Guin</dc:creator>
<dc:creator opf:role="trl">Old Translator</dc:creator>
<dc:creator id="t">New Translator</dc:creator>
<meta refines="#t" property="role">trl</meta>
<dc:identifier>uuid-123</dc:identifier><dc:identifier>{identifier}</dc:identifier>
<dc:language>de-DE</dc:language><dc:publisher>Heyne</dc:publisher><dc:date>2014-04-14</dc:date>
<dc:description>&lt;p&gt;Winter &amp;amp; ice&lt;/p&gt;</dc:description>
<meta name="cover" content="img"/></metadata>
<manifest><item id="img" href="images/my%20cover.jpg" media-type="image/jpeg"/></manifest></package>"""


@pytest.fixture
def root(db):
    yield scanner.ROOT
    for entry in scanner.ROOT.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            entry.chmod(0o700)
            shutil.rmtree(entry)
        else:
            entry.unlink()


def make_epub(path, title="Winter", identifier="urn:isbn:9783453315945"):
    path.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(path, "w") as epub:
        epub.writestr("META-INF/container.xml", CONTAINER)
        epub.writestr("OEBPS/content.opf", OPF.format(title=title, identifier=identifier))
        epub.writestr("OEBPS/images/my cover.jpg", JPEG)
    return path


def scan(db):
    scanner.scan()
    db.expire_all()
    return {file.path: file for file in db.scalars(select(EbookFile))}


def test_epub_metadata(root):
    path = make_epub(root / "a.epub")
    info = metadata.read(path)
    assert (info.title, info.authors) == ("Winter", ["Ursula K. Le Guin"])
    assert (info.isbn13, info.published_year) == ("9783453315945", 2014)
    assert (info.publisher, info.language) == ("Heyne", "German")
    assert info.description == "Winter & ice"
    assert metadata.read_cover(path) == JPEG


@pytest.mark.parametrize("name", ["bad.epub", "bad.pdf", "bad.mobi"])
def test_damaged_files_are_listed_by_name(root, db, name):
    (root / name).write_bytes(b"not an ebook")
    assert metadata.read_cover(root / name) is None
    file = scan(db)[name]
    assert (file.title, file.search_text) == (None, "bad")


def test_oversized_entries_are_refused(root, monkeypatch):
    path = make_epub(root / "a.epub")
    monkeypatch.setattr(metadata, "MAX_COVER", 5)
    assert metadata.read_cover(path) is None
    monkeypatch.setattr(metadata, "MAX_XML", 5)
    assert metadata.read(path).title is None


def test_pdf_and_file_name(root):
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.add_metadata({"/Title": "Momo", "/Author": "Michael Ende; Someone Else"})
    path = root / "book_978-3-522-20275-6.pdf"
    writer.write(path)
    info = metadata.read(path)
    assert (info.title, info.authors) == ("Momo", ["Michael Ende", "Someone Else"])
    assert info.isbn13 == "9783522202756"


def test_search_text():
    file = EbookFile(path="x/Ende, Michael_Momo.pdf", title=None, authors=[], isbn13=None)
    assert file.search_text == "Ende Michael Momo"
    file.title, file.authors = "Momo: Ein Roman (Fischer)", ["Michael Ende", "B"]
    assert file.search_text == "Momo Michael Ende"


def test_scan_finds_ebooks_only(root, db):
    make_epub(root / "sub" / "Größe.EPUB")
    (root / "notes.txt").write_text("x")
    (root / ".hidden.epub").write_text("x")
    (root / "link.epub").symlink_to(root / "sub" / "Größe.EPUB")
    (root / os.fsdecode(b"broken-\xff.epub")).write_bytes(b"x")
    assert list(scan(db)) == ["sub/Größe.EPUB"]
    assert scanner.status.unreadable == 1
    assert scanner.status.error is None


def test_rename_change_and_removal_keep_the_link(root, db):
    path = make_epub(root / "old.epub")
    make_epub(root / "other.epub", title="Other", identifier="x")
    book = Book(title="Winter", authors=[], owned_print=False)
    db.add(book)
    db.flush()
    file = scan(db)["old.epub"]
    file.book_id = book.id
    db.commit()
    file_id, book_id = file.id, book.id

    (root / "sub").mkdir()
    path = path.rename(root / "sub" / "new.epub")
    files = scan(db)
    assert set(files) == {"sub/new.epub", "other.epub"}
    assert (files["sub/new.epub"].id, files["sub/new.epub"].book_id) == (file_id, book_id)

    make_epub(path, title="Second edition")
    file = scan(db)["sub/new.epub"]
    assert (file.id, file.title, file.book_id) == (file_id, "Second edition", book_id)

    path.unlink()
    file = scan(db)["sub/new.epub"]
    assert file.missing and file.book_id == book_id
    make_epub(path, title="Second edition")
    assert not scan(db)["sub/new.epub"].missing


def test_unmounted_directory_changes_nothing(root, db):
    path = make_epub(root / "a.epub")
    scan(db)
    path.unlink()
    assert not scan(db)["a.epub"].missing
    assert "empty" in scanner.status.error


def test_unreadable_directory_changes_nothing(root, db):
    make_epub(root / "sub" / "a.epub")
    make_epub(root / "b.epub", title="B")
    scan(db)
    (root / "sub").chmod(0)
    assert not scan(db)["sub/a.epub"].missing


def test_unreadable_file(root, db):
    make_epub(root / "a.epub").chmod(0)
    assert scan(db) == {}
    assert scanner.status.unreadable == 1


def test_add_from_file(logged_in, root, db):
    file = make_epub(root / "a.epub") and scan(db)["a.epub"]
    inbox = logged_in.get("/inbox").text
    assert "Winter" in inbox and "Inbox (1)" in inbox
    assert f"/add?file={file.id}&amp;q=9783453315945" in inbox

    response = logged_in.post(f"/inbox/{file.id}/add")
    book = db.scalar(select(Book))
    assert response.headers["location"] == f"/inbox?linked={book.id}"
    assert (book.title, book.language, book.published_year) == ("Winter", "German", 2014)
    assert (covers.COVER_DIR / book.cover_path).read_bytes() == JPEG
    assert "Inbox (" not in logged_in.get(response.headers["location"]).text

    page = logged_in.get(f"/books/{book.id}").text
    assert "Download EPUB" in page and "Ebook" in page
    download = logged_in.get(f"/files/{file.id}/download")
    assert download.content == (root / "a.epub").read_bytes()
    assert download.headers["content-type"] == "application/epub+zip"
    assert 'attachment; filename="a.epub"' in download.headers["content-disposition"]

    # Deleting the book returns the file to the inbox, and never touches it on disk.
    logged_in.post(f"/books/{book.id}/delete")
    assert "Inbox (1)" in logged_in.get("/inbox").text
    assert (root / "a.epub").exists()


def test_link_unlink_ignore(logged_in, root, db):
    make_epub(root / "a.epub")
    file_id = scan(db)["a.epub"].id
    url = logged_in.post(
        "/books/new", data={"title": "Other title", "isbn13": "9783453315945"}
    ).headers["location"]
    assert "Link to “Other title”" in logged_in.get("/inbox").text
    # The ISBN exists already
    assert logged_in.post(f"/inbox/{file_id}/add").status_code == 409

    logged_in.post(f"/inbox/{file_id}/link", data={"book": url.rsplit("/", 1)[-1]})
    assert "Download EPUB" in logged_in.get(url).text
    assert logged_in.get(f"/inbox/{file_id}").headers["location"] == url
    logged_in.post(f"/files/{file_id}/unlink")
    assert "Download EPUB" not in logged_in.get(url).text

    logged_in.post(f"/inbox/{file_id}/ignore")
    assert not scan(db)["a.epub"].in_inbox
    assert "Ignored files (1)" in logged_in.get("/inbox").text
    logged_in.post(f"/inbox/{file_id}/restore")
    assert "Inbox (1)" in logged_in.get("/inbox").text
    assert logged_in.post(f"/inbox/{file_id}/link", data={"book": "x"}).status_code == 404


def test_online_match_for_a_file(logged_in, root, db, sources):  # noqa: F811
    make_epub(root / "a.epub", title="Left Hand", identifier="x")
    file_id = scan(db)["a.epub"].id
    results = logged_in.get(f"/add?file={file_id}&q=x").text
    assert f"/add/preview?file={file_id}&amp;source=" in results
    preview = logged_in.get("/add/preview", params={**LEFT_HAND, "file": file_id}).text
    assert f'action="/add?file={file_id}"' in preview and "a.epub" in preview

    sources["https://covers.openlibrary.org/b/id/"] = 404
    response = logged_in.post(f"/add?file={file_id}", data=LEFT_HAND)
    book = db.scalar(select(Book))
    assert response.headers["location"] == f"/inbox?linked={book.id}"
    assert [file.id for file in book.files] == [file_id]
    # The cover inside the ebook replaces the one that could not be downloaded.
    assert (covers.COVER_DIR / book.cover_path).read_bytes() == JPEG

    # A second format of the same book
    make_epub(root / "b.epub", title="Again", identifier="x")
    second = scan(db)["b.epub"].id
    response = logged_in.post(f"/add?file={second}", data=LEFT_HAND)
    assert response.status_code == 409 and "Link the file to this book" in response.text


def test_missing_and_foreign_files_cannot_be_downloaded(logged_in, root, db, tmp_path):
    path = make_epub(root / "a.epub")
    file = scan(db)["a.epub"]
    path.unlink()
    assert logged_in.get(f"/files/{file.id}/download").status_code == 404
    secret = tmp_path / "secret.epub"
    secret.write_text("secret")
    path.symlink_to(secret)
    assert logged_in.get(f"/files/{file.id}/download").status_code == 404
    file.path = os.path.relpath(secret, root)
    db.commit()
    assert logged_in.get(f"/files/{file.id}/download").status_code == 404
