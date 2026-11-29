> **Created with Agentic AI: Beam Free**

# Local PDF Intelligence

A single-user, local-first Retrieval-Augmented Generation (RAG) application for asking natural-language questions across a persistent collection of PDF documents.

## Project status

PDF and DOCX release. Designed for one Windows laptop and reuses an existing LM Studio server for answer generation. OCR, XLSX, cloud deployment, authentication, and multi-user support are explicitly deferred. DOCX citations use page 1 (no physical pages).

## Problem

Finding precise information across several PDFs is time-consuming. The application extracts and indexes PDF text page by page, retrieves relevant passages for a question, and uses the locally hosted LLM to produce a concise answer with verifiable document and physical-page references.

## Features

- PDF and DOCX multi-file upload (up to 50 per batch), each file independently validated and reported. DOCX citations use page 1.
- Configurable per-file size limit (disabled by default; set `UPLOAD_MAX_FILE_SIZE_BYTES` to enforce one), magic-byte/parseability checks, duplicate detection by SHA-256.
- Background indexing with bounded concurrency; documents move `Processing` → `Ready`/`Failed`.
- Page-aware chunking; every chunk carries document ID, original filename, physical page number and offsets.
- Hybrid retrieval: SQLite FTS5 lexical search plus cosine similarity over local vectors, fused by reciprocal-rank fusion.
- Grounded answers: evidence-only prompts, opaque source IDs, strict citation-ID validation, and citations rendered from backend metadata.
- Insufficient-evidence refusal: **"I could not find this in your documents."**
- Persistent documents, indexes, and chat history in SQLite; deletion removes all derived data.
- React/TypeScript UI with document library, chat, clickable citation detail panel, and service status.

## Explicitly deferred

- OCR and scanned-PDF extraction. Scanned pages with no text are reported as unsupported, never silently indexed.
- XLSX (DOCX is now supported; DOCX citations use page 1 since DOCX has no physical pages).
- Printed/roman-numeral page-label interpretation. Citations use 1-based physical PDF page numbers.
- Image, chart, handwriting, and complex visual-table understanding.
- Multi-user access, authentication, cloud hosting, remote access, collaboration.
- Automatic mathematical analysis over extracted tables.

## Environment

- Windows 10 64-bit; Python 3.15.2 on `PATH` (verified).
- Answer model: `nvidia/nemotron-3-nano-4b`, served by the user's existing LM Studio at `http://127.0.0.1:1234/v1`.
- The app never launches, downloads, or maintains a second answer model.
- Backend binds to `127.0.0.1` only. No external services receive document content.

## Setup (Windows PowerShell)

Run each command on its own line. Do not use `&&` in PowerShell 5.1.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```

Keep a terminal with LM Studio running and the `nvidia/nemotron-3-nano-4b` model loaded. The application reuses that server; if it is offline, uploads/indexing still work and answers return a retryable service error.

## Start the application

### One-click (recommended)

Double-click `run.bat`. It will:

1. Start the LM Studio application if it is not already running.
2. Start the LM Studio local server on port `1234` and load `nvidia/nemotron-3-nano-4b`.
3. Start the FastAPI backend on `http://127.0.0.1:8000`.
4. Start the Vite frontend on `http://localhost:5173` and open it in the browser.

### Manual (two terminals)

Backend (terminal 1):

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.main:app --host 127.0.0.1 --port 8000
```

Frontend (terminal 2, optional development server):

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` for the Vite dev UI, or `http://127.0.0.1:8000/ui` for the built UI served by FastAPI. Build the bundled UI with:

```powershell
cd frontend
npm run build
```

Health and diagnostics:

```powershell
python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/status').read().decode())"
```

## Configuration

Copy `.env.example` to `.env` and adjust. Key values:

| Setting | Default | Purpose |
|---|---|---|
| `LM_STUDIO_BASE_URL` | `http://127.0.0.1:1234/v1` | OpenAI-compatible LM Studio endpoint (loopback enforced) |
| `LM_STUDIO_MODEL_ID` | `nvidia/nemotron-3-nano-4b` | Served model ID |
| `UPLOAD_MAX_FILE_SIZE_BYTES` | `0` | Per-file limit in bytes; `0` disables the limit |
| `INDEX_WORKER_COUNT` | `1` | Bounded background indexing threads |
| `CHUNK_SIZE_CHARS` / `CHUNK_OVERLAP_CHARS` | `900` / `150` | Page-local chunking |
| `RETRIEVAL_TOP_K` / `CONTEXT_BUDGET_CHARS` | `8` / `18000` | Evidence bounding (chars; raise for longer answers) |
| `EMBEDDING_MODEL_NAME` | `hashed-lexical-v1` | Offline deterministic fallback embedder |
| `BIND_ADDRESS` / `BIND_PORT` | `127.0.0.1` / `8000` | Loopback-only server |

### Embedding model note

No neural embedding package was installable in the offline environment. The default `hashed-lexical-v1` embedder is a deterministic, normalized feature-hashing vector computed locally on CPU. It is **not** a neural/semantic model. To use a neural model, install `fastembed` and set `EMBEDDING_MODEL_NAME` to a supported model name; the service will load it automatically and fall back with a warning if unavailable. `/api/status` reports whether the active embedder is neural.

## Tests and evaluation

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
.\.venv\Scripts\python.exe tools\evaluate.py
.\.venv\Scripts\python.exe tools\smoke_lm_studio.py
```

`tools/evaluate.py --live` runs the same seed questions through the configured LM Studio endpoint. Without `--live` it uses a deterministic grounded mock, which measures retrieval and citation wiring, not LLM answer quality.

## Data, backups, and reset

- Uploaded PDFs: `data/pdfs/` (generated storage names; originals are never modified).
- Database: `db/local_pdf_intelligence.db` (SQLite with WAL; foreign keys enabled).
- Logs: console output; detailed document content is not logged.
- Backup: stop the backend, then copy `db/local_pdf_intelligence.db` and `data/pdfs/`.
- Reset: stop the backend, delete the DB files and generated PDFs in `data/pdfs/`. Do not delete the supplied corpus files (`LLMs.pdf`, `scammer-agent.pdf`, `WEF_The_Global_Cooperation_Barometer_2024.pdf`).

## Verification results (this machine, 2026-11-25)

- `pytest tests/ -q`: **41 passed** (re-run after LM Studio became available).
- Frontend `npm run build` (tsc + Vite): **passed**.
- Backend startup on `127.0.0.1:8000`: `/api/status` and `/ui` both **200 OK**.
- Live LM Studio smoke test (`tools/smoke_lm_studio.py`): **passed** — `nvidia/nemotron-3-nano-4b` loaded, returned `ready`.
- Live seed evaluation (`tools/evaluate.py --live`): answer correctness **7.25/10**, citation correctness **10.0/10**, negative refusals **3/3**. Per-question fractional scores and full model answers are in `eval_results.json`.
- Indexing (3 supplied PDFs, 57 pages, 276 chunks): **3.74 s total**.
- Retrieval average **32 ms**/query; live generation average **6.7 s**; end-to-end average **6.8 s**/question (within the provisional 10 s target on this machine/model).

Answer score is the fraction of expected key facts present in the model's answer (percentage/decimal equivalents normalized). Citation score is 1 when a cited source matches the expected PDF. Observed weaknesses: E-07 missed the requested pillar-direction details, E-03 omitted the 20–60% table range, and earlier live runs sometimes answered E-10 with "self-reflection" instead of chain-of-thought. These are recorded, not hidden.

Known limitations: neural embeddings were unavailable offline; N-02/N-03 retrieve topically related passages and rely on the live model's instruction-following to refuse (all 3 negatives were refused in the recorded live run); table extraction uses PyMuPDF's `find_tables()` with a layout text fallback.

## Git and handover

The repository is local and private. It has no remote and nothing was pushed or uploaded. The handover ZIP includes `.git` and the complete local commit history; generated data, virtual environments, and node modules are excluded.
