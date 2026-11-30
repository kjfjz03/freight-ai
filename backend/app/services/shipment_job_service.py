import logging
import time
import uuid
from threading import Lock

from backend.app.schemas.shipment import ShipmentComparisonJob
from backend.app.services.shipment_comparison_service import compare_shipment_pair


logger = logging.getLogger(__name__)
_JOB_TTL_SECONDS = 60 * 60
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = Lock()


def create_shipment_job() -> str:
    now = time.time()
    with _JOBS_LOCK:
        expired_jobs = [
            job_id
            for job_id, job in _JOBS.items()
            if now - job["created_at"] > _JOB_TTL_SECONDS
        ]
        for job_id in expired_jobs:
            del _JOBS[job_id]

        job_id = str(uuid.uuid4())
        _JOBS[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "result": None,
            "error": None,
            "created_at": now,
        }

    return job_id


def get_shipment_job(job_id: str) -> ShipmentComparisonJob | None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            return None
        if time.time() - job["created_at"] > _JOB_TTL_SECONDS:
            del _JOBS[job_id]
            return None

        return ShipmentComparisonJob.model_validate(job)


def process_shipment_job(
    job_id: str,
    cmr_bytes: bytes,
    cmr_filename: str,
    invoice_bytes: bytes,
    invoice_filename: str,
) -> None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            return
        job["status"] = "processing"

    try:
        result = compare_shipment_pair(
            cmr_bytes=cmr_bytes,
            cmr_filename=cmr_filename,
            invoice_bytes=invoice_bytes,
            invoice_filename=invoice_filename,
            job_id=job_id,
        )
    except ValueError as exc:
        _finish_job(job_id, status="failed", error=str(exc))
    except Exception:
        logger.exception("Shipment comparison job %s failed", job_id)
        _finish_job(
            job_id,
            status="failed",
            error="Document processing failed. Please try again.",
        )
    else:
        _finish_job(job_id, status="completed", result=result)


def _finish_job(
    job_id: str,
    *,
    status: str,
    result: dict | None = None,
    error: str | None = None,
) -> None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            job.update(status=status, result=result, error=error)
