# freight-ai

FreightAI extracts structured data from transport documents and flags values
that need human review.

## CMR extraction workflow

Run the API from the repository root after installing
`backend/requirements.txt` and configuring `GEMINI_API_KEY`:

```bash
uvicorn backend.app.main:app --reload
```

Upload a PDF CMR to `POST /documents/extract-cmr` using multipart form field
`file`. The response contains the typed CMR fields, OCR evidence and page
reference for specialized gross-weight extraction, plus validation results.
Fields with missing or conflicting evidence, or low OCR confidence, are marked
`needs_review`; this is a review signal rather than a claim that the value is
incorrect.

## CMR and invoice comparison

Submit both PDFs together to `POST /shipments/compare` as multipart fields
`cmr_file` and `invoice_file`. The API returns a job ID; the client polls
`GET /shipments/compare/{job_id}` until the result is ready. The first
comparison checks the CMR number when either document includes it,
sender/consignor, receiver/consignee, gross weight, truck registration, and
trailer registration when either document includes those values. The invoice
seller is compared with the CMR sender; buyer and bill-to are kept separate
from ship-to and are not used as fallbacks. Explicit invoice shipper values
remain supported when no seller is extracted. CMR number and plate comparisons
are omitted when both documents lack those values. Plate values are compared
without case, spaces, or punctuation. Names are compared
case-insensitively with punctuation and
whitespace ignored; weights are compared in kilograms. Each result includes
OCR evidence and page references for both documents. Missing or OCR-unverified
values require review; confirmed disagreements are reported as discrepancies
with a concise Gemini explanation grounded in both OCR snippets. The suggested
verification action is fixed and neutral; the model does not decide which
document is correct. If an explanation fails validation or the model is
unavailable, the discrepancy still appears with an explicit
explanation-unavailable notice.

For local development, job state is held in the FastAPI process for one hour.
Restarting the server loses pending and completed jobs; use a durable queue
and shared job store (for example, Celery with Redis) before multi-worker or
production deployment.

## Evaluating extraction quality

The evaluation runner uses labeled CMR/invoice PDF pairs and makes live OCR
and Gemini calls. Keep documents and reports under the ignored
`data/evaluation/` directory; do not commit real shipment data. Generate a
synthetic smoke-test dataset with six cases covering digital and scan-like
PDFs, matches, weight mismatches, and receiver mismatches:

```bash
python -m backend.app.evaluation.generate_synthetic_dataset
python -m backend.app.evaluation.run \
  --dataset data/evaluation/synthetic/synthetic_labels.jsonl \
  --output data/evaluation/reports/synthetic-baseline.json
```

The generated data is synthetic and its scores are not representative of
real-world document accuracy. For a meaningful benchmark, replace it with
manually verified, consented and anonymized document pairs. Each JSONL row
uses this format:

```json
{"record_id":"pair-001","cmr_pdf":"documents/pair-001-cmr.pdf","invoice_pdf":"documents/pair-001-invoice.pdf","expected":{"cmr":{"sender_name":"Example Transport Ltd","gross_weight_kg":"12400"},"invoice":{"seller_name":"Example Transport Ltd","gross_weight_kg":"12900"},"discrepancies":["gross_weight_kg"]}}
```

Paths are relative to the JSONL file. Label only fields that have been
manually verified; use normalized numeric values (for example, kilograms as
`"12400"`), use explicit `null` for known-missing values, and omit fields that
are not labeled. Then run:

```bash
python -m backend.app.evaluation.run \
  --dataset data/evaluation/labels.jsonl \
  --output data/evaluation/reports/baseline.json
```

The report includes field accuracy, discrepancy precision/recall/F1,
comparison-evidence support/unsupported rates, and mean/p95 processing
latency. Discrepancy precision/recall treat a `needs_review` result as a missed
discrepancy. Scores are undefined (`null`) when a metric has no applicable
examples. No benchmark scores are claimed until a real, labeled dataset is
supplied and evaluated.

## Client upload frontend

Start the API in one terminal:

```bash
uvicorn backend.app.main:app --reload
```

In another terminal, run the React client:

```bash
cd frontend
npm install
npm run dev
```

Open The Vite URL (normally `http://localhost:5173`). The dev server proxies
`/api` requests to `http://127.0.0.1:8000`; set `FREIGHT_API_URL` before
starting Vite to use another backend port or host. For a separately hosted API, set
`VITE_API_BASE_URL` when building the frontend and set `FRONTEND_ORIGINS` on
the API to the exact comma-separated frontend origins.

The API processes uploaded PDFs in memory without storing the original files.
Comparison results are held in process memory for one hour and are lost on
restart. OCR text is sent to Google Gemini for extraction and discrepancy
explanations, so use synthetic or non-sensitive documents for demos.

## Demo deployment (no database)

The backend is designed to run as one instance and one worker: comparison jobs
are kept in that process's memory for one hour. Restarts, sleeping free
instances, multiple workers, or scaling to multiple instances can lose jobs or
make job polling inconsistent.

The backend's Docker image installs the Tesseract OCR executable required for
scanned PDFs and runs with `APP_ENV=production`. It fails closed unless a
strong `DEMO_ACCESS_CODE` is set. Generate one locally, for example:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

For a demo, create a Docker web service from this repository on Render (or a
similar host), then set these backend environment variables in the host's
secret settings:

- `GEMINI_API_KEY`: the Gemini API key.
- `DEMO_ACCESS_CODE`: the generated access code; give it to demo users out of
  band.
- `FRONTEND_ORIGINS`: the exact deployed frontend origin, such as
  `https://your-app.vercel.app`.

Deploy `frontend/` separately on Vercel as a Vite app (build command
`npm run build`, output directory `dist`). Set `VITE_API_BASE_URL` to the
backend URL. The frontend asks for the demo code and keeps it in
`sessionStorage` only; never put the Gemini key or demo code in a `VITE_`
variable. Keep one backend instance and one worker. Free-host plans and
resource limits change; check the provider's current terms before deployment.