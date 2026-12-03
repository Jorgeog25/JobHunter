from dataclasses import dataclass

import pymupdf

MAX_PDF_BYTES = 5_000_000
MAX_PAGES = 20
MAX_TEXT_LENGTH = 50_000

# Native parser diagnostics can include data from malformed documents.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


class PDFExtractionError(ValueError):
    pass


@dataclass(frozen=True)
class ExtractedPDF:
    page_count: int
    text: str


def extract_pdf(content: bytes) -> ExtractedPDF:
    if not content:
        raise PDFExtractionError("The PDF file is empty.")
    if not content.startswith(b"%PDF-"):
        raise PDFExtractionError("The file does not contain a valid PDF header.")

    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass or document.metadata.get("encryption"):
                raise PDFExtractionError("Encrypted PDFs are not supported.")
            if document.is_repaired:
                raise PDFExtractionError("The PDF is corrupted.")
            if not document.page_count:
                raise PDFExtractionError("The PDF has no pages.")
            if document.page_count > MAX_PAGES:
                raise PDFExtractionError(f"The PDF exceeds {MAX_PAGES} pages.")

            parts = []
            remaining = MAX_TEXT_LENGTH
            has_images = False
            for page in document:
                page_text = "\n".join(
                    line for raw_line in page.get_text(sort=True).splitlines()
                    if (line := " ".join(raw_line.split()))
                )
                if page_text:
                    separator = "\n\n" if parts else ""
                    part = (separator + page_text)[:remaining]
                    parts.append(part)
                    remaining -= len(part)
                    if not remaining:
                        break
                elif not parts and not has_images:
                    has_images = bool(page.get_image_info())

            if not parts:
                if has_images:
                    raise PDFExtractionError(
                        "The PDF appears to be scanned and requires OCR."
                    )
                raise PDFExtractionError("The PDF contains no extractable text.")
            return ExtractedPDF(document.page_count, "".join(parts).rstrip())
    except (pymupdf.FileDataError, RuntimeError):
        raise PDFExtractionError("The PDF is corrupted or unreadable.") from None

