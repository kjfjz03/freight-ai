from fastapi import FastAPI, UploadFile, File, HTTPException
from backend.app.services.document_service import process_pdf

app = FastAPI(
    title="FreightAI",
    description="AI-powered transport document intelligence",
    version="0.2.0"
)


@app.get("/")
def home():
    return {
        "message": "FreightAI is running",
        "version": "0.2.0"
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.post("/documents/upload")
async def upload_document(file: UploadFile = File(...)):

    # Check extension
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
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    finally:
        await file.close()