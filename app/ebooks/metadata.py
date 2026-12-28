"""Reads what an ebook file says about itself. Broken files give little, never an error."""

import html
import logging
import os
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

from pypdf import PdfReader

from app.isbn import to_isbn13
from app.metadata import languages

logger = logging.getLogger(__name__)

ROOT = Path(os.environ.get("EBOOK_ROOT", "/ebooks"))

FORMATS = {
    ".epub": "application/epub+zip",
    ".pdf": "application/pdf",
    ".mobi": "application/x-mobipocket-ebook",
    ".azw": "application/vnd.amazon.ebook",
    ".azw3": "application/vnd.amazon.ebook",
}

MAX_XML = 5 * 1024 * 1024
MAX_COVER = 10 * 1024 * 1024
_CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"
_OPF = "{http://www.idpf.org/2007/opf}"
_DC = "{http://purl.org/dc/elements/1.1/}"


@dataclass
class FileMetadata:
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    isbn13: str | None = None
    published_year: int | None = None
    publisher: str | None = None
    language: str | None = None
    description: str | None = None


def read(path: Path) -> FileMetadata:
    metadata = FileMetadata()
    try:
        if path.suffix.lower() == ".epub":
            metadata = _read_epub(path)
        elif path.suffix.lower() == ".pdf":
            metadata = _read_pdf(path)
    except OSError:
        raise
    except Exception as error:
        # Ebooks can be damaged in countless ways; the file name still helps.
        logger.warning("No metadata from %s: %s", path, error)
    metadata.isbn13 = metadata.isbn13 or _find_isbn(path.stem)
    return metadata


def read_cover(path: Path) -> bytes | None:
    """The cover image of an EPUB, if it has one."""
    if path.suffix.lower() != ".epub":
        return None
    try:
        with zipfile.ZipFile(path) as epub:
            opf_path, package = _open_package(epub)
            items = {item.get("id"): item for item in package.iter(f"{_OPF}item")}
            cover = next(
                (i for i in items.values() if "cover-image" in i.get("properties", "").split()),
                None,
            )
            if cover is None:
                named = package.find(f".//{_OPF}meta[@name='cover']")
                cover = items.get(named.get("content")) if named is not None else None
            if cover is None:
                return None
            name = posixpath.join(posixpath.dirname(opf_path), unquote(cover.get("href", "")))
            return _read_entry(epub, posixpath.normpath(name), MAX_COVER)
    except Exception as error:
        logger.warning("No cover from %s: %s", path, error)
        return None


def _clean(text: str | None) -> str | None:
    """Plain text on one line, without HTML and without NUL, which PostgreSQL rejects."""
    text = html.unescape(re.sub(r"<[^>]*>", " ", text or "")).replace("\0", "")
    return " ".join(text.split()) or None


def _find_isbn(text: str) -> str | None:
    for candidate in re.findall(r"(?<![0-9])97[89](?:[- ]?[0-9]){10}(?![0-9])", text):
        if isbn := to_isbn13(candidate):
            return isbn
    return None


def _read_entry(archive: zipfile.ZipFile, name: str, limit: int) -> bytes:
    with archive.open(name) as entry:
        data = entry.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{name} is too large")
    return data


def _open_package(epub: zipfile.ZipFile) -> tuple[str, ElementTree.Element]:
    """Path and content of the file that describes the EPUB."""
    container = ElementTree.fromstring(_read_entry(epub, "META-INF/container.xml", MAX_XML))
    rootfile = container.find(f".//{_CONTAINER}rootfile")
    if rootfile is None:
        raise ValueError("no package file")
    path = rootfile.get("full-path", "")
    return path, ElementTree.fromstring(_read_entry(epub, path, MAX_XML))


def _read_epub(path: Path) -> FileMetadata:
    with zipfile.ZipFile(path) as epub:
        _, package = _open_package(epub)

    def texts(name: str) -> list[str]:
        values = (_clean("".join(e.itertext())) for e in package.iter(f"{_DC}{name}"))
        return [value for value in values if value]

    # EPUB 2 gives the role as an attribute, EPUB 3 in a separate element.
    roles = {
        meta.get("refines", "").removeprefix("#"): (meta.text or "").strip()
        for meta in package.iter(f"{_OPF}meta")
        if meta.get("property") == "role"
    }
    authors = []
    for creator in package.iter(f"{_DC}creator"):
        name = _clean("".join(creator.itertext()))
        role = creator.get(f"{_OPF}role") or roles.get(creator.get("id", "")) or "aut"
        if name and role == "aut" and name not in authors:
            authors.append(name)

    year = re.search(r"\b(1[0-9]{3}|20[0-9]{2})\b", " ".join(texts("date")[:1]))
    isbns = (
        _find_isbn(value) or to_isbn13(value.lower().removeprefix("urn:").removeprefix("isbn:"))
        for value in texts("identifier")
    )
    return FileMetadata(
        title=next(iter(texts("title")), None),
        authors=authors,
        isbn13=next((isbn for isbn in isbns if isbn), None),
        published_year=int(year[0]) if year else None,
        publisher=next(iter(texts("publisher")), None),
        language=languages.name_from_tag(next(iter(texts("language")), "")),
        description=next(iter(texts("description")), None),
    )


def _read_pdf(path: Path) -> FileMetadata:
    with path.open("rb") as file:
        info = PdfReader(file).metadata
        title, author = (info.title, info.author) if info else (None, None)
    names = (_clean(name) for name in re.split(r"[;&]", str(author or "")))
    return FileMetadata(
        title=_clean(str(title or "")), authors=[name for name in names if name]
    )
