"""Uploading an ebook on the page "Add book"."""

from collections.abc import AsyncIterator
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from starlette.datastructures import UploadFile

from app.ebooks import auto_add, upload
from app.routes.add import Target
from app.routes.books import Db
from app.routes.inbox import with_suggestions
from app.templating import templates

router = APIRouter()
templates.env.globals["max_upload"] = upload.MAX_SIZE
FORM_OVERHEAD = 10_000


async def read_upload(request: Request) -> AsyncIterator[UploadFile | None]:
    """The chosen file. Runs after the login check, so strangers cannot fill the disk."""
    length = request.headers.get("content-length", "")
    if not length.isdecimal() or int(length) > upload.MAX_SIZE + FORM_OVERHEAD:
        yield None
        return
    async with request.form(max_files=1) as form:
        file = form.get("file")
        yield file if isinstance(file, UploadFile) else None


@router.post("/add/upload")
def upload_ebook(
    request: Request, db: Db, file: Annotated[UploadFile | None, Depends(read_upload)]
) -> Response:
    try:
        if file is None or not file.filename:
            raise upload.UploadError("Please choose a file of up to 500 MB.")
        ebook = upload.save(db, file.filename, file.file)
    except upload.UploadError as error:
        context = {"q": "", "result": None, "on_shelf": {}, "target": Target()}
        context["upload_error"] = str(error)
        return templates.TemplateResponse(
            request, "add.html", context, status_code=error.status_code
        )

    auto_add.add_now(db, ebook)
    db.refresh(ebook)
    if ebook.book_id:
        return RedirectResponse(f"/books/{ebook.book_id}?uploaded=1", status_code=303)
    [entry] = with_suggestions(db, [ebook])
    if entry.suggestion or ebook.ignored:
        return RedirectResponse(f"/inbox/{ebook.id}", status_code=303)
    query = urlencode({"file": ebook.id, "q": ebook.search_text})
    return RedirectResponse(f"/add?{query}", status_code=303)
