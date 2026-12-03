import random
import tempfile

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.app.api.cv_upload import MAX_REQUEST_BYTES
from backend.app.main import app
from backend.app.services.pdf import MAX_PDF_BYTES, MAX_TEXT_LENGTH

URL = "/api/cv/extract"


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def make_pdf(*texts: str, scanned: bool = False, encrypted: bool = False) -> bytes:
    with pymupdf.open() as document:
        for text in texts:
            page = document.new_page()
            if text:
                page.insert_text((40, 40), text)
            if scanned:
                image = pymupdf.Pixmap(
                    pymupdf.csRGB, pymupdf.IRect(0, 0, 10, 10), False
                )
                image.clear_with(128)
                page.insert_image(pymupdf.Rect(40, 40, 80, 80), pixmap=image)
        if encrypted:
            return document.tobytes(
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                owner_pw="synthetic-owner",
                user_pw="synthetic-user",
            )
        return document.tobytes()


def upload(client, content, filename="synthetic.pdf", media_type="application/pdf"):
    return client.post(URL, files={"file": (filename, content, media_type)})


def test_extract_normalized_text_and_metadata(client):
    response = upload(client, make_pdf("Python   developer\n\nSQL", "Second page"))
    text = "Python developer\nSQL\n\nSecond page"
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "filename": "synthetic.pdf",
        "page_count": 2,
        "character_count": len(text),
        "extracted_text": text,
    }


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (b"not a PDF", "valid PDF header"),
        (b"%PDF-1.7\ntruncated", "corrupted"),
        (make_pdf("", encrypted=True), "Encrypted"),
        (make_pdf(""), "no extractable text"),
        (make_pdf("", scanned=True), "requires OCR"),
        (make_pdf(*([""] * 21)), "exceeds 20 pages"),
    ],
)
def test_invalid_pdf(client, content, message):
    response = upload(client, content)
    assert response.status_code == 422
    assert message in response.json()["detail"]


@pytest.mark.parametrize(
    ("filename", "media_type"),
    [("synthetic.txt", "application/pdf"), ("synthetic.pdf", "text/plain")],
)
def test_rejects_wrong_file_type(client, filename, media_type):
    assert upload(client, b"example", filename, media_type).status_code == 415


def test_rejects_pdf_over_file_limit(client):
    assert upload(client, b"x" * (MAX_PDF_BYTES + 1)).status_code == 413


def test_rejects_oversized_content_length_before_parsing(client):
    response = client.post(URL, headers={"Content-Length": str(MAX_REQUEST_BYTES + 1)})
    assert response.status_code == 413


def test_rejects_oversized_stream_without_content_length(client):
    def chunks():
        yield b"x" * (MAX_REQUEST_BYTES + 1)

    response = client.post(
        URL,
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=example"},
    )
    assert response.status_code == 413


def test_rejects_incomplete_multipart(client):
    response = client.post(
        URL,
        content=(
            b"--example\r\nContent-Disposition: form-data; "
            b'name="file"; filename="synthetic.pdf"\r\n'
            b"Content-Type: application/pdf\r\n\r\n%PDF-1.7"
        ),
        headers={"Content-Type": "multipart/form-data; boundary=example"},
    )
    assert response.status_code == 400


def test_openapi_exposes_pdf_upload_field(client):
    operation = client.get("/openapi.json").json()["paths"][URL]["post"]
    schema = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert schema["required"] == ["file"]
    assert schema["properties"]["file"] == {"type": "string", "format": "binary"}


def test_caps_extracted_text(client):
    line = "Synthetic text " * 7
    response = upload(client, make_pdf(*(["\n".join([line] * 45)] * 20)))
    assert response.status_code == 200
    payload = response.json()
    assert payload["page_count"] == 20
    assert payload["character_count"] == len(payload["extracted_text"])
    assert MAX_TEXT_LENGTH - 2 <= payload["character_count"] <= MAX_TEXT_LENGTH


def test_upload_does_not_create_temporary_files(client, monkeypatch):
    def unexpected_file(*args, **kwargs):
        pytest.fail("The upload attempted to create a temporary file.")

    monkeypatch.setattr(tempfile, "TemporaryFile", unexpected_file)
    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", unexpected_file)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", unexpected_file)
    with pymupdf.open(stream=make_pdf("Synthetic CV")) as document:
        document.embfile_add("synthetic.bin", random.Random(0).randbytes(2_000_000))
        pdf = document.tobytes()
    assert len(pdf) > 2_000_000
    assert upload(client, pdf).status_code == 200
    assert upload(client, b"x" * (MAX_PDF_BYTES + 1)).status_code == 413
