import re
from datetime import date, datetime
from pathlib import Path, PurePosixPath

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ColumnElement,
    DateTime,
    ForeignKey,
    Text,
    and_,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)


class LoginSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# Reading status; None if the reader has not chosen one
STATUSES = {"want": "Want to read", "reading": "Reading", "read": "Read"}


class Book(Base):
    __tablename__ = "books"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="books_rating_check"),
        CheckConstraint("status IN ('want', 'reading', 'read')", name="books_status_check"),
        CheckConstraint(
            "read_on IS NULL OR coalesce(status, '') = 'read'", name="books_read_on_check"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    subtitle: Mapped[str | None] = mapped_column(Text)
    authors: Mapped[list[str]] = mapped_column(ARRAY(Text))
    isbn13: Mapped[str | None] = mapped_column(Text, unique=True)
    published_year: Mapped[int | None]
    first_published_year: Mapped[int | None]
    publisher: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None]
    description: Mapped[str | None] = mapped_column(Text)
    owned_print: Mapped[bool]
    source: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(Text)
    cover_path: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)  # a key of STATUSES
    read_on: Mapped[date | None]
    rating: Mapped[int | None]
    comments: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    quotes: Mapped[list["Quote"]] = relationship(
        order_by="Quote.id", cascade="all, delete-orphan", passive_deletes=True
    )
    # Files outlive their book: the database sets their book_id to NULL.
    files: Mapped[list["EbookFile"]] = relationship(
        order_by="EbookFile.path", passive_deletes="all"
    )

    @property
    def owned(self) -> str:
        forms = [("ebook", self.files), ("in print", self.owned_print)]
        return ", ".join(name for name, present in forms if present).capitalize()


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    # Text, as e-readers have locations and some pages roman numerals
    page: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EbookFile(Base):
    __tablename__ = "ebook_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int | None] = mapped_column(
        ForeignKey("books.id", ondelete="SET NULL"), index=True
    )
    path: Mapped[str] = mapped_column(Text, unique=True)  # relative to the ebook directory
    size: Mapped[int] = mapped_column(BigInteger)
    modified_ns: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(Text, index=True)
    # What the file says about itself
    title: Mapped[str | None] = mapped_column(Text)
    authors: Mapped[list[str]] = mapped_column(ARRAY(Text))
    isbn13: Mapped[str | None] = mapped_column(Text)
    missing: Mapped[bool]
    ignored: Mapped[bool]
    # Files are added automatically only once, so that the reader can undo it.
    auto_checked: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    @hybrid_property
    def in_inbox(self) -> bool:
        return self.book_id is None and not self.missing and not self.ignored

    @in_inbox.inplace.expression
    @classmethod
    def _in_inbox(cls) -> ColumnElement[bool]:
        return and_(cls.book_id.is_(None), ~cls.missing, ~cls.ignored)

    @property
    def stem(self) -> str:
        return PurePosixPath(self.path).stem

    @property
    def format(self) -> str:
        return PurePosixPath(self.path).suffix[1:].upper()

    @property
    def search_text(self) -> str:
        """What to search for online to find the book of this file."""
        if self.isbn13:
            return self.isbn13
        if self.title:
            # Subtitles and additions in brackets rarely match exactly.
            main = re.split(r"[:(\[]| - ", self.title)[0].strip() or self.title
            return " ".join([main, *self.authors[:1]])
        return " ".join(re.findall(r"[^\W_]+", self.stem))

    def link(self, book: Book) -> None:
        self.ignored, self.auto_checked = False, True
        book.files.append(self)

    def location(self, root: Path) -> Path | None:
        """The file itself, if it is there and really inside the ebook directory."""
        path = root / self.path
        inside = path.resolve().is_relative_to(root.resolve())
        return path if inside and path.is_file() else None
