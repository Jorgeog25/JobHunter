import logging

from fastapi import HTTPException, Request
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.requests import ClientDisconnect

from ..services.pdf import MAX_PDF_BYTES

MAX_MULTIPART_OVERHEAD = 16_384
MAX_REQUEST_BYTES = MAX_PDF_BYTES + MAX_MULTIPART_OVERHEAD
_multipart_logger = logging.Logger(__name__)
_multipart_logger.disabled = True


def invalid_upload() -> HTTPException:
    return HTTPException(400, "Send one PDF in the multipart field 'file'.")


class PDFUpload:
    def __init__(self) -> None:
        self.content = bytearray()
        self.filename = ""
        self.headers: dict[bytes, bytes] = {}
        self.header_name = bytearray()
        self.header_value = bytearray()
        self.header_bytes = 0
        self.complete = False

    def begin_part(self) -> None:
        if self.filename:
            raise invalid_upload()

    def add_header_bytes(
        self, target: bytearray, data: bytes, start: int, end: int
    ) -> None:
        self.header_bytes += end - start
        if self.header_bytes > MAX_MULTIPART_OVERHEAD:
            raise invalid_upload()
        target.extend(data[start:end])

    def add_header_name(self, data: bytes, start: int, end: int) -> None:
        self.add_header_bytes(self.header_name, data, start, end)

    def add_header_value(self, data: bytes, start: int, end: int) -> None:
        self.add_header_bytes(self.header_value, data, start, end)

    def finish_header(self) -> None:
        self.headers[bytes(self.header_name).lower()] = bytes(self.header_value)
        self.header_name.clear()
        self.header_value.clear()

    def finish_headers(self) -> None:
        disposition, options = parse_options_header(self.headers.get(b"content-disposition"))
        raw_name = options.get(b"filename", b"")
        if disposition != b"form-data" or options.get(b"name") != b"file" or not raw_name:
            raise invalid_upload()
        decoded_name = raw_name.decode("utf-8", errors="replace").replace("\\", "/")
        self.filename = decoded_name.rsplit("/", 1)[-1]
        content_type, _ = parse_options_header(self.headers.get(b"content-type"))
        if content_type != b"application/pdf" or not self.filename.lower().endswith(".pdf"):
            raise HTTPException(415, "Upload a PDF file with media type application/pdf.")

    def add_content(self, data: bytes, start: int, end: int) -> None:
        if len(self.content) + end - start > MAX_PDF_BYTES:
            raise HTTPException(413, "The PDF exceeds 5 MB.")
        self.content.extend(data[start:end])

    def finish(self) -> None:
        self.complete = True


async def read_pdf_upload(request: Request) -> tuple[str, bytes]:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            size = int(content_length)
        except ValueError:
            raise invalid_upload() from None
        if size < 0:
            raise invalid_upload()
        if size > MAX_REQUEST_BYTES:
            raise HTTPException(413, "The multipart request is too large.")

    media_type, options = parse_options_header(request.headers.get("content-type"))
    boundary = options.get(b"boundary", b"")
    if media_type != b"multipart/form-data" or not 1 <= len(boundary) <= 70:
        raise invalid_upload()

    upload = PDFUpload()
    parser = MultipartParser(boundary, {
        "on_part_begin": upload.begin_part,
        "on_header_field": upload.add_header_name,
        "on_header_value": upload.add_header_value,
        "on_header_end": upload.finish_header,
        "on_headers_finished": upload.finish_headers,
        "on_part_data": upload.add_content,
        "on_end": upload.finish,
    })
    # Malformed multipart diagnostics can contain bytes from the upload.
    parser.logger = _multipart_logger
    received = 0
    try:
        async for chunk in request.stream():
            received += len(chunk)
            if received > MAX_REQUEST_BYTES:
                raise HTTPException(413, "The multipart request is too large.")
            parser.write(chunk)
        parser.finalize()
    except (MultipartParseError, ClientDisconnect):
        raise invalid_upload() from None
    finally:
        parser.close()

    if not upload.complete or not upload.filename:
        raise invalid_upload()
    return upload.filename, bytes(upload.content)
