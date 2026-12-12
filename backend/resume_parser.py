"""
resume_parser.py
----------------
Handles validation and text extraction for uploaded PDF resumes.
Uses PyPDF2 to safely read PDF pages while rejecting invalid, empty,
oversized, encrypted, or image-only PDFs.
"""

import os
import re
from PyPDF2 import PdfReader
from PyPDF2.errors import PdfReadError

# Maximum allowed PDF file size: 5 MB
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024

# Minimum number of readable characters required for a valid text resume
MIN_EXTRACTED_CHARS = 50


class PDFValidationError(Exception):
    """Raised when an uploaded PDF fails validation or cannot be parsed."""


def validate_pdf_file(file_path: str) -> None:
    """
    Validate that the file exists, is within the allowed size limit,
    and begins with the standard PDF magic header (%PDF-).
    """
    if not os.path.isfile(file_path):
        raise PDFValidationError("Uploaded file could not be found on the server.")

    file_size = os.path.getsize(file_path)
    if file_size == 0:
        raise PDFValidationError("The uploaded PDF file is empty.")

    if file_size > MAX_FILE_SIZE_BYTES:
        max_mb = MAX_FILE_SIZE_BYTES // (1024 * 1024)
        raise PDFValidationError(
            f"The uploaded PDF exceeds the maximum allowed size of {max_mb} MB."
        )

    # Check the PDF magic bytes to reject renamed non-PDF files
    try:
        with open(file_path, "rb") as pdf_file:
            header = pdf_file.read(5)
    except OSError as exc:
        raise PDFValidationError("Could not read the uploaded PDF file.") from exc

    if header != b"%PDF-":
        raise PDFValidationError(
            "Invalid file format. Please upload a valid PDF document."
        )


def _clean_extracted_text(raw_text: str) -> str:
    """
    Clean up extra whitespace and blank lines from extracted PDF text
    while keeping paragraph structure readable for the LLM.
    """
    # Normalize Windows/Mac line endings to Unix newlines
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    # Collapse multiple spaces/tabs on a line into a single space
    text = re.sub(r"[ \t]+", " ", text)
    # Collapse 3+ consecutive newlines into 2 newlines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text_from_pdf(file_path: str) -> str:
    """
    Validate a PDF file and extract all readable text from its pages.

    Args:
        file_path: Absolute or relative path to the temporary PDF file.

    Returns:
        Cleaned plain text extracted from the PDF.

    Raises:
        PDFValidationError: If the file is invalid, encrypted, corrupted,
                            or contains no extractable text.
    """
    validate_pdf_file(file_path)

    try:
        reader = PdfReader(file_path)
    except PdfReadError as exc:
        raise PDFValidationError(
            "The PDF file appears to be corrupted or malformed."
        ) from exc
    except Exception as exc:
        raise PDFValidationError(
            "Unable to open the uploaded PDF file. Please try exporting it again."
        ) from exc

    # Handle password-protected PDFs safely
    if reader.is_encrypted:
        try:
            decrypt_result = reader.decrypt("")
            if decrypt_result == 0:
                raise PDFValidationError(
                    "This PDF is password-protected. Please upload an unlocked PDF."
                )
        except PDFValidationError:
            raise
        except Exception as exc:
            raise PDFValidationError(
                "This PDF is encrypted and cannot be read. Please upload an unlocked PDF."
            ) from exc

    if len(reader.pages) == 0:
        raise PDFValidationError("The uploaded PDF has no pages.")

    page_texts = []
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
            if text.strip():
                page_texts.append(text)
        except Exception:
            # Skip unreadable page streams but continue reading remaining pages
            continue

    combined_text = _clean_extracted_text("\n\n".join(page_texts))

    if len(combined_text) < MIN_EXTRACTED_CHARS:
        raise PDFValidationError(
            "Could not extract enough readable text from this PDF. "
            "If it is a scanned image-only PDF, please export a text-based PDF and try again."
        )

    return combined_text
