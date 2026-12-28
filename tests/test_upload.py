import errno

import pytest
from sqlalchemy import func, select

from app.ebooks import upload
from app.models import Book, EbookFile
from tests.test_auto_add import TITLE, known  # noqa: F401
from tests.test_ebooks import make_epub, root, scan  # noqa: F401


@pytest.fixture
def send(logged_in, root):  # noqa: F811
    def send(name, content):
        return logged_in.post("/add/upload", files={"file": (name, content)})

    return send


@pytest.fixture
def epub(tmp_path):
    def epub(**details):
        return make_epub(tmp_path / "x.epub", **details).read_bytes()

    return epub


def names(root):  # noqa: F811
    return sorted(path.name for path in root.iterdir())


def test_clear_match_goes_to_the_shelf(send, epub, root, db, known, logged_in):  # noqa: F811
    content = epub(title=TITLE)
    location = send("Größe 1.EPUB", content).headers["location"]
    book = db.scalar(select(Book))
    assert location == f"/books/{book.id}?uploaded=1"
    page = logged_in.get(location).text
    assert "Your ebook is on the shelf" in page and "Download EPUB" in page
    assert (root / "Größe 1.epub").read_bytes() == content
    assert (root / "Größe 1.epub").stat().st_mode & 0o777 == 0o664
    # The next scan knows the file already.
    assert len(scan(db)) == 1 and db.scalar(select(func.count(Book.id))) == 1


def test_unclear_file_leads_to_the_search(send, epub, root, db, logged_in):  # noqa: F811
    location = send("a.epub", epub(title="Momo", identifier="x")).headers["location"]
    file = db.scalar(select(EbookFile))
    assert location.startswith(f"/add?file={file.id}&q=Momo")
    assert "a.epub" in logged_in.get(location).text


def test_book_on_the_shelf_is_suggested(send, epub, db, logged_in):
    logged_in.post("/books/new", data={"title": "Momo"})
    location = send("a.epub", epub(title="Momo", identifier="x")).headers["location"]
    assert location == f"/inbox/{db.scalar(select(EbookFile.id))}"
    assert " selected>Momo" in logged_in.get(location).text


def test_nothing_is_stored_twice_or_replaced(send, epub, root, db):  # noqa: F811
    first = epub(title="One", identifier="x")
    send("a.epub", first)
    send("b.epub", first)
    assert names(root) == ["a.epub"]
    send("a.epub", epub(title="Two", identifier="x"))
    assert names(root) == ["a (2).epub", "a.epub"]
    assert (root / "a.epub").read_bytes() == first


def test_missing_file_comes_back_to_its_book(send, epub, root, db, logged_in):  # noqa: F811
    content = epub(title="One", identifier="x")
    send("a.epub", content)
    make_epub(root / "other.epub", title="Other", identifier="x")
    file = scan(db)["a.epub"]
    logged_in.post(f"/inbox/{file.id}/add")
    (root / "a.epub").unlink()
    file = scan(db)["a.epub"]
    assert file.missing
    location = send("new.epub", content).headers["location"]
    assert location == f"/books/{file.book_id}?uploaded=1"
    db.expire_all()
    assert (file.path, file.missing) == ("new.epub", False)


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("a.txt", b"x", "Please choose an EPUB"),
        ("epub", b"x", "Please choose an EPUB"),
        ("a.epub", b"x", "not a valid EPUB"),
        ("a.pdf", b"x", "not a valid PDF"),
        ("a.mobi", b"", "empty"),
    ],
)
def test_other_files_are_refused(send, root, db, name, content, message):  # noqa: F811
    response = send(name, content)
    assert response.status_code == 422 and message in response.text
    assert names(root) == [] and db.scalar(select(EbookFile)) is None


def test_no_file_and_too_large(logged_in, send, root, monkeypatch):  # noqa: F811
    assert logged_in.post("/add/upload", data={"file": "x"}).status_code == 422
    monkeypatch.setattr(upload, "MAX_SIZE", 10)
    response = send("a.mobi", b"x" * 20_000)
    assert response.status_code == 422 and "up to 500 MB" in response.text
    assert names(root) == []


def test_directory_without_write_access(send, epub, root):  # noqa: F811
    root.chmod(0o500)
    try:
        response = send("a.epub", epub())
    finally:
        root.chmod(0o700)
    assert response.status_code == 500 and "may not write" in response.text


def test_full_disk_leaves_nothing_behind(send, epub, root, monkeypatch):  # noqa: F811
    def full(*args):
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(upload.shutil, "copyfileobj", full)
    assert "not enough space" in send("a.epub", epub()).text
    assert names(root) == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("../../etc/x.epub", "x.epub"),
        ("C:\\books\\x.PDF", "x.pdf"),
        ("..hidden.epub", "hidden.epub"),
        ("a\nb:c?.epub", "ab_c_.epub"),
        (" .epub", "ebook.epub"),
    ],
)
def test_names(name, expected):
    assert "".join(upload.clean_name(name)) == expected


def test_long_names():
    stem, _ = upload.clean_name("ä" * 300 + ".epub")
    assert stem == "ä" * (upload.MAX_NAME // 2)


def test_login_comes_first(client, root):  # noqa: F811
    response = client.post("/add/upload", files={"file": ("a.mobi", b"x")})
    assert response.headers["location"] == "/login"
    assert names(root) == []
