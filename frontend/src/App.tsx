import { useState, type ChangeEvent, type DragEvent, type FormEvent } from 'react'
import './App.css'

const MAX_FILE_SIZE = 10 * 1024 * 1024
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
const ACCESS_CODE_SESSION_KEY = 'freightai-demo-access-code'

type DocumentKind = 'cmr' | 'invoice'
type ComparisonStatus = 'match' | 'mismatch' | 'needs_review'
type ShipmentStatus = 'passed' | 'discrepancy_detected' | 'needs_review'

interface ComparisonEvidence {
  value: string | null
  document_id: string
  filename: string
  page: number | null
  evidence: string | null
  supported_by_ocr: boolean
}

interface FieldComparison {
  field: string
  cmr_field: string
  invoice_field: string
  status: ComparisonStatus
  cmr: ComparisonEvidence
  invoice: ComparisonEvidence
  difference: string | null
  unit: string | null
  review_reason: string | null
  explanation: {
    field: string
    summary: string
    recommended_action: string
  } | null
  explanation_error: string | null
}

interface ShipmentComparison {
  shipment_id: string
  documents: Record<string, {
    document_id: string
    original_filename: string
    page_count: number
  }>
  cmr: Record<string, unknown>
  invoice: Record<string, unknown>
  comparisons: FieldComparison[]
  validation: {
    status: ShipmentStatus
    fields_with_discrepancies: string[]
    fields_requiring_review: string[]
  }
}

interface ComparisonJob {
  job_id: string
  status: 'queued' | 'processing' | 'completed' | 'failed'
  result: ShipmentComparison | null
  error: string | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isEvidence(value: unknown): value is ComparisonEvidence {
  return isRecord(value)
    && (value.value === null || typeof value.value === 'string')
    && typeof value.document_id === 'string'
    && typeof value.filename === 'string'
    && (value.page === null || typeof value.page === 'number')
    && (value.evidence === null || typeof value.evidence === 'string')
    && typeof value.supported_by_ocr === 'boolean'
}

function isShipmentComparison(value: unknown): value is ShipmentComparison {
  if (!isRecord(value) || !isRecord(value.validation)) return false

  const validStatus = ['passed', 'discrepancy_detected', 'needs_review']
    .includes(String(value.validation.status))
  const validComparisons = Array.isArray(value.comparisons)
    && value.comparisons.every((comparison) => isRecord(comparison)
      && typeof comparison.field === 'string'
      && ['match', 'mismatch', 'needs_review'].includes(String(comparison.status))
      && isEvidence(comparison.cmr)
      && isEvidence(comparison.invoice)
      && (comparison.explanation === null
        || (isRecord(comparison.explanation)
          && typeof comparison.explanation.summary === 'string'
          && typeof comparison.explanation.recommended_action === 'string'))
      && (comparison.explanation_error === null
        || typeof comparison.explanation_error === 'string'))

  return typeof value.shipment_id === 'string'
    && isRecord(value.documents)
    && isRecord(value.cmr)
    && isRecord(value.invoice)
    && validStatus
    && Array.isArray(value.validation.fields_with_discrepancies)
    && Array.isArray(value.validation.fields_requiring_review)
    && validComparisons
}

function isComparisonJob(value: unknown): value is ComparisonJob {
  return isRecord(value)
    && typeof value.job_id === 'string'
    && ['queued', 'processing', 'completed', 'failed'].includes(String(value.status))
    && (value.result === null || isShipmentComparison(value.result))
    && (value.error === null || typeof value.error === 'string')
}

function formatError(payload: unknown, status: number): string {
  if (isRecord(payload) && typeof payload.detail === 'string') {
    return payload.detail
  }
  if (isRecord(payload) && Array.isArray(payload.detail)) {
    return payload.detail
      .map((item) => isRecord(item) && typeof item.msg === 'string' ? item.msg : '')
      .filter(Boolean)
      .join(' ')
  }
  return `The comparison request failed (${status}). Please try again.`
}

function formatFileSize(size: number): string {
  return size >= 1024 * 1024
    ? `${(size / (1024 * 1024)).toFixed(1)} MB`
    : `${Math.max(1, Math.round(size / 1024))} KB`
}

function fieldLabel(field: string): string {
  const labels: Record<string, string> = {
    cmr_number: 'CMR number',
    shipper: 'Shipper / seller',
    receiver: 'Receiver / buyer',
    gross_weight_kg: 'Gross weight',
    vehicle_registration: 'Truck / tractor registration (plate)',
    trailer_registration: 'Trailer registration (plate)',
  }
  return labels[field] ?? field.replaceAll('_', ' ')
}

function statusLabel(status: ComparisonStatus | ShipmentStatus): string {
  const labels: Record<ComparisonStatus | ShipmentStatus, string> = {
    match: 'Match',
    mismatch: 'Discrepancy',
    needs_review: 'Needs review',
    passed: 'No discrepancies',
    discrepancy_detected: 'Discrepancy detected',
  }
  return labels[status]
}

function displayValue(value: string | null, field: string): string {
  if (value === null || value.trim() === '') return 'Not extracted'
  return field === 'gross_weight_kg' ? `${value} kg` : value
}

function DocumentUpload({
  kind,
  title,
  description,
  file,
  error,
  onChoose,
  onRemove,
}: {
  kind: DocumentKind
  title: string
  description: string
  file: File | null
  error: string | null
  onChoose: (kind: DocumentKind, file: File | null) => void
  onRemove: (kind: DocumentKind) => void
}) {
  const [isDragging, setIsDragging] = useState(false)

  function selectFile(selected: File | undefined) {
    if (!selected) return
    if (!selected.name.toLowerCase().endsWith('.pdf') || selected.size === 0) {
      onChoose(kind, null)
      return
    }
    if (selected.size > MAX_FILE_SIZE) {
      onChoose(kind, null)
      return
    }
    onChoose(kind, selected)
  }

  function onInputChange(event: ChangeEvent<HTMLInputElement>) {
    selectFile(event.target.files?.[0])
    event.target.value = ''
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setIsDragging(false)
    selectFile(event.dataTransfer.files[0])
  }

  return (
    <div
      className={`upload-card${isDragging ? ' is-dragging' : ''}${error ? ' has-error' : ''}`}
      onDragEnter={(event) => {
        event.preventDefault()
        setIsDragging(true)
      }}
      onDragOver={(event) => event.preventDefault()}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setIsDragging(false)
        }
      }}
      onDrop={onDrop}
    >
      <input
        id={`${kind}-file`}
        className="visually-hidden"
        type="file"
        accept=".pdf,application/pdf"
        onChange={onInputChange}
        aria-label={`Choose ${title} PDF`}
      />
      {file ? (
        <div className="selected-file">
          <div className="file-icon" aria-hidden="true">PDF</div>
          <div className="file-details">
            <span className="file-name">{file.name}</span>
            <span className="file-size">{formatFileSize(file.size)} · Ready to compare</span>
          </div>
          <button
            type="button"
            className="remove-file"
            onClick={() => onRemove(kind)}
            aria-label={`Remove ${title} PDF`}
          >
            Remove
          </button>
        </div>
      ) : (
        <label className="upload-prompt" htmlFor={`${kind}-file`}>
          <span className="upload-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none">
              <path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5M5 15.5v3A1.5 1.5 0 006.5 20h11a1.5 1.5 0 001.5-1.5v-3" />
            </svg>
          </span>
          <span className="upload-cta">Choose a PDF or drop it here</span>
          <span className="upload-description">{description}</span>
        </label>
      )}
      <div className="upload-card-footer">
        <span className="document-type">{title}</span>
        <span className="file-limit">PDF · up to 10 MB</span>
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
    </div>
  )
}

function EvidencePanel({
  title,
  evidence,
  field,
}: {
  title: string
  evidence: ComparisonEvidence
  field: string
}) {
  return (
    <div className="evidence-panel">
      <div className="evidence-heading">
        <span>{title}</span>
        <span>{evidence.page === null ? 'Page unavailable' : `Page ${evidence.page}`}</span>
      </div>
      <strong className="evidence-value">{displayValue(evidence.value, field)}</strong>
      <p className="evidence-quote">
        {evidence.evidence ?? 'No matching OCR evidence was found on the document.'}
      </p>
      <span className={`evidence-source${evidence.supported_by_ocr ? '' : ' is-unverified'}`}>
        {evidence.supported_by_ocr ? 'Evidence found in OCR' : 'Evidence not verified'}
      </span>
    </div>
  )
}

function App() {
  const [demoAccessCode, setDemoAccessCode] = useState(
    () => window.sessionStorage.getItem(ACCESS_CODE_SESSION_KEY) ?? '',
  )
  const [accessCodeInput, setAccessCodeInput] = useState('')
  const [accessError, setAccessError] = useState<string | null>(null)
  const [isCheckingAccess, setIsCheckingAccess] = useState(false)
  const [cmrFile, setCmrFile] = useState<File | null>(null)
  const [invoiceFile, setInvoiceFile] = useState<File | null>(null)
  const [fileErrors, setFileErrors] = useState<Record<DocumentKind, string | null>>({
    cmr: null,
    invoice: null,
  })
  const [result, setResult] = useState<ShipmentComparison | null>(null)
  const [requestError, setRequestError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  async function submitAccessCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const code = accessCodeInput.trim()
    if (!code) {
      setAccessError('Enter the demo access code to continue.')
      return
    }

    setIsCheckingAccess(true)
    setAccessError(null)
    try {
      const response = await fetch(`${API_BASE_URL}/auth/check`, {
        headers: { Authorization: `Bearer ${code}` },
      })
      const payload: unknown = await response.json().catch(() => null)
      if (!response.ok) {
        throw new Error(formatError(payload, response.status))
      }

      window.sessionStorage.setItem(ACCESS_CODE_SESSION_KEY, code)
      setDemoAccessCode(code)
      setAccessCodeInput('')
    } catch (error) {
      setAccessError(
        error instanceof TypeError
          ? 'Could not reach the FreightAI API. Try again shortly.'
          : error instanceof Error
            ? error.message
            : 'Could not verify the access code.',
      )
    } finally {
      setIsCheckingAccess(false)
    }
  }

  function lockDemo() {
    window.sessionStorage.removeItem(ACCESS_CODE_SESSION_KEY)
    setDemoAccessCode('')
    setResult(null)
    setCmrFile(null)
    setInvoiceFile(null)
  }

  function chooseFile(kind: DocumentKind, file: File | null) {
    const setter = kind === 'cmr' ? setCmrFile : setInvoiceFile
    setter(file)
    setResult(null)
    setRequestError(null)
    setFileErrors((current) => ({
      ...current,
      [kind]: file
        ? null
        : 'Choose a PDF file under 10 MB.',
    }))
  }

  function removeFile(kind: DocumentKind) {
    if (kind === 'cmr') setCmrFile(null)
    else setInvoiceFile(null)
    setFileErrors((current) => ({ ...current, [kind]: null }))
    setResult(null)
  }

  function clearForm() {
    setCmrFile(null)
    setInvoiceFile(null)
    setFileErrors({ cmr: null, invoice: null })
    setRequestError(null)
    setResult(null)
  }

  async function submitComparison(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!cmrFile || !invoiceFile) {
      setFileErrors({
        cmr: cmrFile ? null : 'Add a CMR PDF to continue.',
        invoice: invoiceFile ? null : 'Add an invoice PDF to continue.',
      })
      return
    }

    setIsSubmitting(true)
    setRequestError(null)
    setResult(null)

    const formData = new FormData()
    formData.append('cmr_file', cmrFile)
    formData.append('invoice_file', invoiceFile)

    try {
      const response = await fetch(`${API_BASE_URL}/shipments/compare`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${demoAccessCode}` },
        body: formData,
      })
      let payload: unknown = await response.json().catch(() => null)

      if (!response.ok) {
        throw new Error(formatError(payload, response.status))
      }
      if (!isComparisonJob(payload)) {
        throw new Error('The server returned an unexpected job response.')
      }

      let job = payload
      const maxPolls = 180
      let pollIntervalMs = 2000
      for (let attempt = 0; attempt < maxPolls; attempt += 1) {
        if (job.status === 'completed' && job.result) {
          setResult(job.result)
          return
        }
        if (job.status === 'failed') {
          throw new Error(job.error ?? 'Document processing failed. Please try again.')
        }

        await new Promise((resolve) => window.setTimeout(resolve, pollIntervalMs))
        pollIntervalMs = Math.min(pollIntervalMs + 1000, 5000)
        const statusResponse = await fetch(
          `${API_BASE_URL}/shipments/compare/${encodeURIComponent(job.job_id)}`,
          { headers: { Authorization: `Bearer ${demoAccessCode}` } },
        )
        payload = await statusResponse.json().catch(() => null)
        if (!statusResponse.ok) {
          throw new Error(formatError(payload, statusResponse.status))
        }
        if (!isComparisonJob(payload)) {
          throw new Error('The server returned an unexpected job status.')
        }
        job = payload
      }

      throw new Error(
        'This comparison is taking longer than expected. Please try again later.',
      )
    } catch (error) {
      setRequestError(
        error instanceof TypeError
          ? 'Could not reach the FreightAI API. Check that the backend is running and try again.'
          : error instanceof Error
            ? error.message
            : 'Unable to compare these documents. Please try again.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  const matchCount = result?.comparisons.filter((item) => item.status === 'match').length ?? 0
  const issueCount = result?.comparisons.filter((item) => item.status !== 'match').length ?? 0

  if (!demoAccessCode) {
    return (
      <div className="app-shell">
        <header className="topbar">
          <a className="brand" href="/" aria-label="FreightAI home">
            Freight<span className="brand-light">AI</span>
          </a>
          <div className="topbar-label">
            <span className="topbar-dot" />
            Private demo
          </div>
        </header>
        <main className="page-content">
          <section className="intro">
            <div className="eyebrow"><span /> DOCUMENT INTELLIGENCE</div>
            <h1>FreightAI demo</h1>
            <p>Enter the access code provided by the demo administrator.</p>
          </section>
          <form className="comparison-form access-form" onSubmit={submitAccessCode}>
            <label htmlFor="demo-access-code">Demo access code</label>
            <input
              id="demo-access-code"
              type="password"
              autoComplete="current-password"
              value={accessCodeInput}
              onChange={(event) => setAccessCodeInput(event.target.value)}
              disabled={isCheckingAccess}
              required
            />
            {accessError && <p className="field-error" role="alert">{accessError}</p>}
            <button
              className="compare-button"
              type="submit"
              disabled={isCheckingAccess}
            >
              {isCheckingAccess ? 'Checking code…' : 'Continue'}
            </button>
          </form>
        </main>
        <footer className="page-footer">
          <span>FreightAI</span>
          <span>Demo access is required.</span>
        </footer>
      </div>
    )
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="FreightAI home">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 32 32" fill="none">
              <path d="M5 9.5h14v12H5zM19 13h5l4 4v4h-9z" />
              <circle cx="10" cy="23" r="2.5" />
              <circle cx="23" cy="23" r="2.5" />
              <path d="M9 13h6m-6 4h4" />
            </svg>
          </span>
          <span>Freight<span className="brand-light">AI</span></span>
        </a>
        <div className="topbar-label">
          <span className="topbar-dot" />
          Transport document review
        </div>
        <button type="button" className="text-button" onClick={lockDemo}>
          Lock demo
        </button>
      </header>

      <main className="page-content">
        <section className="intro">
          <div className="eyebrow"><span /> DOCUMENT INTELLIGENCE</div>
          <h1>Compare shipment documents</h1>
          <p>
            Upload a CMR and its invoice. FreightAI checks key shipment details
            and shows the evidence behind every result.
          </p>
        </section>

        <form className="comparison-form" onSubmit={submitComparison}>
          <div className="section-heading">
            <div>
              <span className="step-number">01</span>
              <h2>Add your documents</h2>
            </div>
            <span className="required-note">Both documents required</span>
          </div>

          <div className="upload-grid">
            <DocumentUpload
              kind="cmr"
              title="CMR consignment note"
              description="The transport document"
              file={cmrFile}
              error={fileErrors.cmr}
              onChoose={chooseFile}
              onRemove={removeFile}
            />
            <DocumentUpload
              kind="invoice"
              title="Commercial invoice"
              description="The invoice for this shipment"
              file={invoiceFile}
              error={fileErrors.invoice}
              onChoose={chooseFile}
              onRemove={removeFile}
            />
          </div>

          <div className="form-footer">
            <p className="privacy-note">
              PDFs are processed in memory and not retained by FreightAI.
              Extracted text is sent to Google Gemini for analysis. Use
              non-sensitive demo documents only.
            </p>
            <button
              className="compare-button"
              type="submit"
              disabled={isSubmitting}
            >
              {isSubmitting ? (
                <>
                  <span className="spinner" aria-hidden="true" />
                  Comparing documents
                </>
              ) : (
                <>
                  Compare documents
                  <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
                    <path d="M4 10h12m-5-5 5 5-5 5" />
                  </svg>
                </>
              )}
            </button>
          </div>
        </form>

        {requestError && (
          <div className="request-error" role="alert">
            <span className="alert-icon" aria-hidden="true">!</span>
            <div>
              <strong>We couldn’t compare these documents</strong>
              <p>{requestError}</p>
            </div>
          </div>
        )}

        {isSubmitting && (
          <div className="processing-note" role="status" aria-live="polite">
            <span className="spinner spinner-dark" aria-hidden="true" />
            <div>
              <strong>Reviewing both documents</strong>
              <p>Text extraction and field comparison can take a little while.</p>
            </div>
          </div>
        )}

        {result && (
          <section className="results" aria-live="polite">
            <div className="section-heading results-heading">
              <div>
                <span className="step-number">02</span>
                <h2>Comparison results</h2>
              </div>
              <button type="button" className="text-button" onClick={clearForm}>
                Start a new comparison
              </button>
            </div>

            <div className={`summary-banner status-${result.validation.status}`}>
              <span className="summary-status-icon" aria-hidden="true">
                {result.validation.status === 'passed' ? '✓' : result.validation.status === 'needs_review' ? '!' : '↔'}
              </span>
              <div className="summary-copy">
                <strong>{statusLabel(result.validation.status)}</strong>
                <p>
                  {result.validation.status === 'passed'
                    ? 'All compared fields match across the two documents.'
                    : result.validation.status === 'needs_review'
                      ? 'Some fields are missing or need a person to verify the source evidence.'
                      : 'At least one field differs between the CMR and invoice.'}
                </p>
              </div>
              <div className="summary-counts">
                <span><strong>{matchCount}</strong> matches</span>
                <span><strong>{issueCount}</strong> to review</span>
              </div>
            </div>

            <div className="results-list">
              {result.comparisons.map((comparison) => (
                <article className="comparison-card" key={comparison.field}>
                  <div className="comparison-card-heading">
                    <h3>{fieldLabel(comparison.field)}</h3>
                    <span className={`status-pill status-pill-${comparison.status}`}>
                      <span className="status-dot" />
                      {statusLabel(comparison.status)}
                    </span>
                  </div>
                  <div className="evidence-grid">
                    <EvidencePanel
                      title="CMR"
                      evidence={comparison.cmr}
                      field={comparison.field}
                    />
                    <EvidencePanel
                      title="Invoice"
                      evidence={comparison.invoice}
                      field={comparison.field}
                    />
                  </div>
                  {comparison.difference !== null && (
                    <p className="difference-note">
                      Difference: <strong>{comparison.difference} {comparison.unit}</strong>
                    </p>
                  )}
                  {comparison.explanation && (
                    <div className="ai-explanation">
                      <div className="explanation-label">
                        <span className="sparkle" aria-hidden="true">✦</span>
                        AI explanation
                        <span>Based on extracted values and cited OCR</span>
                      </div>
                      <p>{comparison.explanation.summary}</p>
                      <p className="recommended-action">
                        <strong>Suggested check:</strong>{' '}
                        {comparison.explanation.recommended_action}
                      </p>
                    </div>
                  )}
                  {comparison.explanation_error && (
                    <p className="explanation-unavailable">
                      {comparison.explanation_error}
                    </p>
                  )}
                  {comparison.review_reason && (
                    <p className="review-reason">{comparison.review_reason}</p>
                  )}
                </article>
              ))}
            </div>

            <p className="results-disclaimer">
              Automated comparison is decision support, not a substitute for
              reviewing the original documents.
            </p>
          </section>
        )}
      </main>

      <footer className="page-footer">
        <span>FreightAI</span>
        <span>Document evidence stays attached to each comparison.</span>
      </footer>
    </div>
  )
}

export default App
