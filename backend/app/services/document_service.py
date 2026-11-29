
import uuid

import fitz

from ai.ocr.pdf_ocr_service import extract_pdf_pages


MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


def process_pdf(
    file_bytes: bytes,
    original_filename: str,
    include_cmr_fields: bool = True,
) -> dict:

    # 1. Validate file size
    if len(file_bytes) > MAX_FILE_SIZE:
        raise ValueError("File exceeds the 10 MB limit.")

    # 2. Validate PDF signature
    if not file_bytes.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file.")

    # 3. Generate unique document ID
    document_id = str(uuid.uuid4())

    # 4. Read PDF metadata
    try:
        pdf_document = fitz.open(
            stream=file_bytes,
            filetype="pdf"
        )

        if pdf_document.is_encrypted:
            pdf_document.close()
            raise ValueError("Encrypted PDFs are not supported.")

        page_count = len(pdf_document)
        metadata = pdf_document.metadata or {}

        pdf_document.close()

    except ValueError:
        raise

    except Exception as exc:
        raise ValueError(
            "Could not read or process the PDF."
        ) from exc

    # 5. Extract digital text or use OCR
    extracted_pages = extract_pdf_pages(
        file_bytes,
        include_cmr_fields=include_cmr_fields,
    )

    # 6. Calculate total extracted characters
    total_characters = sum(
        len(page["text"])
        for page in extracted_pages
    )

    # 7. Return document information
    return {
        "document_id": document_id,
        "original_filename": original_filename,
        "file_size": len(file_bytes),
        "page_count": page_count,
        "metadata": metadata,
        "pages": extracted_pages,
        "total_characters": total_characters
    }
