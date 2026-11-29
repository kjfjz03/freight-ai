# FreightAI frontend

The client uploads a CMR and invoice to the FreightAI API, polls the
comparison job, and displays field-by-field results with OCR evidence.

From this directory:

```bash
npm install
npm run dev
```

The Vite development server proxies API calls to `http://127.0.0.1:8000` by
default; set `FREIGHT_API_URL` to proxy to another local backend. Set
`VITE_API_BASE_URL` to the deployed API base URL when building for a separate
frontend/API origin.
