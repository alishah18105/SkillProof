"""Secure backend CV text extraction for PDF (PyMuPDF) and DOCX (python-docx)."""

import io
import re
from typing import Tuple

from fastapi import status

from app.core.errors import AppError

MAX_EXTRACTED_CHARS = 25_000
MAX_PDF_PAGES = 15
MIN_MEANINGFUL_TEXT_CHARS = 40

# Simple PII minimization before sending CV text to Gemini
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-()]{7,}\d)(?!\d)")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def minimize_pii(text: str) -> str:
    """Redact obvious email addresses and phone numbers before LLM analysis."""
    redacted = _EMAIL_RE.sub("[EMAIL]", text)
    redacted = _PHONE_RE.sub("[PHONE]", redacted)
    redacted = _MULTI_NEWLINE_RE.sub("\n\n", redacted)
    return redacted.strip()


def _extract_pdf_text_with_pypdf(data: bytes) -> Tuple[str, int]:
    """Pure-Python PDF fallback (used when Windows Application Control blocks _mupdf.pyd)."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise AppError(
            message="PDF extraction library is not available on the server.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="EXTRACTOR_NOT_AVAILABLE",
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise AppError(
            message="The PDF file appears to be corrupted or unreadable.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="CORRUPTED_PDF",
        ) from exc

    if reader.is_encrypted:
        raise AppError(
            message="Password-protected PDFs cannot be analyzed. Please upload an unlocked PDF.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="ENCRYPTED_PDF",
        )
    if len(reader.pages) == 0:
        raise AppError(
            message="The uploaded PDF contains no pages.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EMPTY_DOCUMENT",
        )

    pages_to_read = min(len(reader.pages), MAX_PDF_PAGES)
    chunks = [reader.pages[i].extract_text() or "" for i in range(pages_to_read)]
    raw_text = "\n".join(chunks).strip()
    if len(raw_text) < MIN_MEANINGFUL_TEXT_CHARS:
        raise AppError(
            message=(
                "No selectable text was found in this PDF. It appears to be a "
                "scanned or image-only document, and OCR support is not currently "
                "available. Please upload a text-based PDF or DOCX file."
            ),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="SCANNED_PDF_UNSUPPORTED",
        )
    return raw_text, len(raw_text)


def _extract_pdf_text(data: bytes) -> Tuple[str, int]:
    try:
        import fitz  # PyMuPDF (primary extractor; used on Linux/Render & permitted Windows)
    except (ImportError, OSError):
        return _extract_pdf_text_with_pypdf(data)

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise AppError(
            message="The PDF file appears to be corrupted or unreadable.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="CORRUPTED_PDF",
        ) from exc

    try:
        if doc.is_encrypted:
            raise AppError(
                message="Password-protected PDFs cannot be analyzed. Please upload an unlocked PDF.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="ENCRYPTED_PDF",
            )
        if doc.page_count == 0:
            raise AppError(
                message="The uploaded PDF contains no pages.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="EMPTY_DOCUMENT",
            )

        pages_to_read = min(doc.page_count, MAX_PDF_PAGES)
        chunks = [doc.load_page(i).get_text("text") or "" for i in range(pages_to_read)]
        raw_text = "\n".join(chunks).strip()
        if len(raw_text) < MIN_MEANINGFUL_TEXT_CHARS:
            raise AppError(
                message=(
                    "No selectable text was found in this PDF. It appears to be a "
                    "scanned or image-only document, and OCR support is not currently "
                    "available. Please upload a text-based PDF or DOCX file."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                code="SCANNED_PDF_UNSUPPORTED",
            )
        return raw_text, len(raw_text)
    finally:
        doc.close()


def _extract_docx_text(data: bytes) -> Tuple[str, int]:
    try:
        from docx import Document
    except ImportError as exc:
        raise AppError(
            message="DOCX extraction dependency (python-docx) is not installed on the server.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="EXTRACTOR_NOT_AVAILABLE",
        ) from exc

    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise AppError(
            message="The DOCX file appears to be corrupted or unreadable.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="CORRUPTED_DOCX",
        ) from exc

    parts = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))

    raw_text = "\n".join(parts).strip()
    if len(raw_text) < MIN_MEANINGFUL_TEXT_CHARS:
        raise AppError(
            message="The uploaded DOCX file does not contain enough readable text to analyze.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EMPTY_DOCUMENT",
        )
    return raw_text, len(raw_text)


def extract_cv_text(filename: str, data: bytes) -> Tuple[str, int]:
    """Extract, minimize PII, and cap length of CV text from PDF or DOCX bytes.

    Returns (sanitized_text_for_llm, original_char_count).
    """
    if not data:
        raise AppError(
            message="The CV file is empty.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="EMPTY_DOCUMENT",
        )

    lower_name = (filename or "").lower()
    if lower_name.endswith(".pdf"):
        raw_text, raw_len = _extract_pdf_text(data)
    elif lower_name.endswith(".docx"):
        raw_text, raw_len = _extract_docx_text(data)
    elif lower_name.endswith(".doc"):
        raise AppError(
            message=(
                "Legacy .doc files cannot be analyzed automatically yet. "
                "Please convert your CV to PDF or DOCX and upload again."
            ),
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            code="UNSUPPORTED_DOC_FORMAT",
        )
    else:
        raise AppError(
            message="Unsupported CV file format. Only text-based PDF and DOCX files can be analyzed.",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            code="UNSUPPORTED_FILE_TYPE",
        )

    minimized = minimize_pii(raw_text)
    if len(minimized) > MAX_EXTRACTED_CHARS:
        minimized = minimized[:MAX_EXTRACTED_CHARS]
    return minimized, raw_len
