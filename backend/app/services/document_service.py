import fitz
import uuid

from pathlib import Path


UPLOAD_DIR = Path("data/raw/uploads")
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def process_pdf(file_bytes: bytes, original_filename: str) -> dict:
    """
    Validate, store, and extract information from a PDF.
    """

    # 1. Check file size
    if len(file_bytes) > MAX_FILE_SIZE:
        raise ValueError("File exceeds the 10 MB limit.")

    # 2. Verify PDF signature
    if not file_bytes.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file.")

    # 3. Generate a unique filename
    document_id = str(uuid.uuid4())
    stored_filename = f"{document_id}.pdf"

    file_path = UPLOAD_DIR / stored_filename

    # 4. Open PDF and extract text
    try:
        pdf_document = fitz.open(stream=file_bytes, filetype="pdf")

        if pdf_document.is_encrypted:
            pdf_document.close()
            raise ValueError("Encrypted PDFs are not supported.")

        page_count = len(pdf_document)
        extracted_pages = []

        for page_number, page in enumerate(pdf_document, start=1):
            text = page.get_text("text")

            extracted_pages.append({
                "page": page_number,
                "text": text.strip()
            })

        metadata = pdf_document.metadata or {}

        pdf_document.close()

    except ValueError:
        raise

    except Exception as exc:
        raise ValueError("Could not read or process the PDF.") from exc

    # 5. Store the original file
    file_path.write_bytes(file_bytes)

    # 6. Return document information
    return {
        "document_id": document_id,
        "original_filename": original_filename,
        "stored_filename": stored_filename,
        "file_size": len(file_bytes),
        "page_count": page_count,
        "metadata": metadata,
        "pages": extracted_pages,
        "total_characters": sum(
            len(page["text"]) for page in extracted_pages
        )
    }