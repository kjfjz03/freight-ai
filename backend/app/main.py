
import logging
import os
from secrets import compare_digest

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware

from backend.app.services.document_service import MAX_FILE_SIZE, process_pdf
from backend.app.services.extraction_service import (
    extract_cmr_fields,
)
from backend.app.services.validation_service import build_field_metadata
from backend.app.schemas.document import CMRExtractionResponse
from backend.app.schemas.shipment import ShipmentComparisonJob
from backend.app.services.shipment_job_service import (
    create_shipment_job,
    get_shipment_job,
    process_shipment_job,
)


logger = logging.getLogger(__name__)


def require_demo_access(
    authorization: str | None = Header(default=None),
) -> None:
    expected_code = os.getenv("DEMO_ACCESS_CODE")
    is_production = os.getenv("APP_ENV", "development").lower() == "production"

    if not expected_code or (is_production and len(expected_code) < 32):
        if is_production:
            raise HTTPException(
                status_code=503,
                detail="A strong demo access code is not configured on the server.",
            )
        return

    scheme, _, supplied_code = (authorization or "").partition(" ")
    if (
        scheme.lower() != "bearer"
        or not supplied_code
        or not compare_digest(supplied_code, expected_code)
    ):
        raise HTTPException(
            status_code=401,
            detail="A valid demo access code is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def _read_pdf_upload(file: UploadFile) -> tuple[bytes, str]:
    filename = file.filename
    if not filename or not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are accepted.",
        )

    file_bytes = await file.read(MAX_FILE_SIZE + 1)

    if not file_bytes:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )

    if len(file_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="PDF file exceeds the 10 MB limit.",
        )

    return file_bytes, filename


app = FastAPI(
    title="FreightAI",
    description="AI-powered transport document intelligence",
    version="0.3.0"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "FRONTEND_ORIGINS",
            "http://localhost:5173",
        ).split(",")
        if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {
        "message": "FreightAI is running",
        "version": "0.3.0"
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/auth/check", dependencies=[Depends(require_demo_access)])
def check_demo_access():
    return {"status": "authorized"}


@app.post(
    "/documents/upload",
    dependencies=[Depends(require_demo_access)],
)
async def upload_document(file: UploadFile = File(...)):

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are accepted."
        )

    try:
        file_bytes = await file.read(10 * 1024 * 1024 + 1)

        if not file_bytes:
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty."
            )

        result = process_pdf(
            file_bytes=file_bytes,
            original_filename=file.filename
        )

        return result

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    finally:
        await file.close()



@app.post(
    "/documents/extract-cmr",
    response_model=CMRExtractionResponse,
    dependencies=[Depends(require_demo_access)],
)
async def extract_cmr_document(file: UploadFile = File(...)):

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are accepted."
        )

    try:
        file_bytes = await file.read(10 * 1024 * 1024 + 1)

        if not file_bytes:
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty."
            )

        if len(file_bytes) > 10 * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail="PDF file exceeds the 10 MB limit."
            )

        # Step 1: Process PDF
        document = process_pdf(
            file_bytes=file_bytes,
            original_filename=file.filename
        )

        # Step 2: Combine full-page OCR
        ocr_text = "\n\n".join(
            f"--- PAGE {page['page']} ---\n{page['text']}"
            for page in document["pages"]
        )

        if not ocr_text.strip():
            raise HTTPException(
                status_code=422,
                detail="No readable text was found in the PDF."
            )

        # Step 3: Collect specialized OCR fields
        specialized_fields = []

        for page in document["pages"]:
            for field_name, field_data in page.get("cmr_fields", {}).items():
                specialized_fields.append({
                    "page": page["page"],
                    "field_name": field_name,
                    **field_data
                })

        # Step 4: Extract using Gemini
        try:
            cmr_data = extract_cmr_fields(
                ocr_text=ocr_text,
                specialized_fields=specialized_fields
            )
            field_metadata = build_field_metadata(
                cmr_data=cmr_data,
                specialized_fields=specialized_fields,
            )

        except Exception as exc:
            logger.exception("CMR extraction pipeline failed")

            raise HTTPException(
                status_code=502,
                detail="AI extraction failed. Please try again."
            ) from exc

        # Step 5: Return result
        return {
            "document_id": document["document_id"],
            "original_filename": document["original_filename"],
            "page_count": document["page_count"],
            "ocr_characters": document["total_characters"],
            "specialized_fields_detected": len(specialized_fields),
            "cmr": cmr_data.model_dump(mode="json"),
            "field_metadata": field_metadata,
            "validation": {
                "status": (
                    "needs_review"
                    if any(
                        field.get("requires_review", False)
                        for field in field_metadata.values()
                    )
                    else "passed"
                ),
                "fields_requiring_review": [
                    field_name
                    for field_name, field in field_metadata.items()
                    if field.get("requires_review", False)
                ],
            },
        }

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    finally:
        await file.close()


@app.post(
    "/shipments/compare",
    response_model=ShipmentComparisonJob,
    status_code=202,
    dependencies=[Depends(require_demo_access)],
)
async def compare_shipment_documents(
    background_tasks: BackgroundTasks,
    cmr_file: UploadFile = File(...),
    invoice_file: UploadFile = File(...),
):
    try:
        cmr_bytes, cmr_filename = await _read_pdf_upload(cmr_file)
        invoice_bytes, invoice_filename = await _read_pdf_upload(invoice_file)

        job_id = create_shipment_job()
        background_tasks.add_task(
            process_shipment_job,
            job_id,
            cmr_bytes,
            cmr_filename,
            invoice_bytes,
            invoice_filename,
        )
        return {
            "job_id": job_id,
            "status": "queued",
            "result": None,
            "error": None,
        }

    except HTTPException:
        raise

    finally:
        await cmr_file.close()
        await invoice_file.close()


@app.get(
    "/shipments/compare/{job_id}",
    response_model=ShipmentComparisonJob,
    dependencies=[Depends(require_demo_access)],
)
async def get_shipment_comparison(job_id: str):
    job = get_shipment_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Comparison job not found.")
    return job
