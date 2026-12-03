from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from ..services.pdf import PDFExtractionError, extract_pdf
from .cv_upload import read_pdf_upload

router = APIRouter(prefix="/api/cv", tags=["CV"])


class CVExtractionResponse(BaseModel):
    filename: str
    page_count: int
    character_count: int
    extracted_text: str


@router.post(
    "/extract",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def extract_cv(request: Request, response: Response) -> CVExtractionResponse:
    filename, content = await read_pdf_upload(request)
    try:
        pdf = extract_pdf(content)
    except PDFExtractionError as error:
        raise HTTPException(422, str(error)) from None
    response.headers["Cache-Control"] = "no-store"
    return CVExtractionResponse(
        filename=filename,
        page_count=pdf.page_count,
        character_count=len(pdf.text),
        extracted_text=pdf.text,
    )
