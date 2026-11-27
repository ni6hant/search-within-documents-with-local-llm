> **Created with Agentic AI: Beam Free**

# Implementation Plan

## Guiding approach

Implement a small vertical slice first, then expand. Inspect the existing repository before creating or replacing files. Preserve useful existing code and conventions. The plan is sequential, but the coding agent should continue through all phases autonomously unless blocked by a genuinely critical decision.

## Phase 0 — Repository and environment inspection

Tasks:
- Inspect repository structure, Git status, existing code, and project instructions.
- Check whether the project is already inside a Git repository. Reuse it if present; otherwise run `git init` in the project root.
- Inspect existing history and preserve all user changes. Do not configure a remote or contact any hosting service.
- Add/verify `.gitignore` before staging files, then create an initial meaningful checkpoint after reviewing the staged diff.
- Confirm the OS is Windows 10 64-bit.
- Run `python --version` and verify it reports Python 3.15.2. Run `python -c "import sys; print(sys.executable)"` to record the exact interpreter path, and `where.exe python` to inspect PATH resolution.
- Use `python` for all Python commands (for example, `python -m venv .venv` and `.venv\Scripts\python.exe -m pip install -r requirements.txt`). Do not invoke `python3`.
- Use PowerShell-compatible commands, one command per line. Do not use `&&`; Windows PowerShell 5.1 does not support that chaining operator. Do not use Bash syntax or assume WSL.
- Test all selected dependencies against Python 3.15.2. If a dependency is incompatible or has no supported wheel, document the exact package/version/error and stop for user approval before changing Python versions or installing another interpreter.
- Verify LM Studio is reachable at `http://127.0.0.1:1234`.
- Call the OpenAI-compatible models endpoint and record the actual served model ID without assuming it.
- Inspect available RAM/VRAM only through ordinary system diagnostics; do not change LM Studio model settings.
- Confirm supplied PDFs are available under `data/pdfs` or document the discovered path.
- Identify whether the repository already contains a frontend/backend that should be reused.

Completion:
- A short environment report exists.
- No existing work has been overwritten.
- Configuration defaults are established.

## Phase 1 — Project skeleton and configuration

Tasks:
- Create backend/frontend structure appropriate to repository.
- Add typed settings for storage path, SQLite path, upload limit, worker count, embedding model/device, LM Studio URL/model, timeouts, chunk size/overlap, retrieval top-K, and context budget.
- Add `.env.example`, `.gitignore`, dependency lock/requirements, and setup instructions.
- Bind the backend to loopback by default.

Completion:
- Backend starts.
- Health endpoint works.
- Configuration validation and error messages are tested.

## Phase 2 — PDF upload and document lifecycle

Tasks:
- Implement multi-file upload with streaming-to-disk.
- Validate extension, PDF magic/signature, size, parseability, and encrypted/password-protected state.
- Use generated internal IDs and safe stored filenames.
- Create SQLite schema and document status lifecycle.
- Implement list, detail, and delete APIs.
- Ensure each file in a batch succeeds/fails independently.

Completion:
- Ten files can be submitted in one batch.
- Oversized and non-PDF inputs are rejected.
- Document status is visible.
- Deletion removes original files and database records safely.

## Phase 3 — PDF extraction and page-aware chunking

Tasks:
- Implement page iteration from first through final page.
- Store 1-based physical page numbers.
- Extract text with PyMuPDF.
- Detect no-text PDFs and report OCR unsupported.
- Evaluate table detection for supplied PDFs and implement structured extraction only where reliable.
- Chunk within page boundaries, preserving source metadata.
- Record extraction metrics and parser errors.

Completion:
- Unit tests prove first and last page coverage.
- Every chunk has valid document and page provenance.
- A scanned-only fixture is reported honestly.
- Table limitations are documented.

## Phase 4 — Embeddings and local retrieval

Tasks:
- Integrate a small local CPU embedding model through FastEmbed/ONNX or a similarly lightweight supported library.
- Persist model identity and vectors.
- Add SQLite FTS5 lexical index.
- Implement vector cosine ranking and lexical/vector rank fusion.
- Add optional document filtering and bounded top-K/context selection.
- Ensure only Ready documents are searchable.

Completion:
- Retrieval tests work without LM Studio.
- Exact names/numbers and semantic paraphrases retrieve expected chunks.
- Index can be rebuilt if model/vector dimensions change.

## Phase 5 — LM Studio integration and grounded answers

Tasks:
- Implement an OpenAI-compatible client for `http://127.0.0.1:1234/v1`.
- Discover model ID or accept explicit config override.
- Add connection health check, timeouts, bounded output, and single-request concurrency.
- Build evidence-only prompts with opaque citation IDs.
- Implement no-evidence refusal path and citation validation.
- Keep conversation context for follow-ups but re-run retrieval for each question.
- Store chat sessions, messages, and citations.

Completion:
- Mocked tests cover success, timeout, invalid model, malformed output, refusal, and invalid citation IDs.
- Manual test against live LM Studio returns citations generated from application metadata.

## Phase 6 — User interface

Tasks:
- Build document library, upload flow, processing states, chat sessions, question input, and answer view.
- Show source document name and physical page number.
- Make citation open an excerpt/detail panel.
- Add document selection filter if practical.
- Add service status for backend, embedding model, and LM Studio.

Completion:
- Main upload-to-answer workflow works through browser UI.
- Errors and loading states are clear.
- UI remains responsive during indexing.

## Phase 7 — Persistence, deletion, and recovery

Tasks:
- Verify documents, chunks, embeddings, and chat survive restart.
- Recover or safely fail jobs interrupted during shutdown.
- Make deletion invalidate retrieval immediately and clean all derived records.
- Prevent a stale worker from re-inserting a deleted document.
- Add backup/export guidance if appropriate.

Completion:
- Restart and deletion acceptance tests pass.
- No deleted document appears in search.

## Phase 8 — Evaluation and performance tuning

Tasks:
- Run the test set in `TEST_CASES.md` against the supplied PDFs.
- Score answer correctness and citation correctness separately.
- Add negative questions to measure refusal behaviour.
- Measure extraction, embedding, retrieval, generation, and end-to-end times.
- Test at least 10-file batch behaviour with bounded concurrency.
- Tune chunking, top-K, context budget, and worker count based on evidence.
- Do not weaken refusal thresholds merely to improve answer rate.

Completion:
- Evaluation report records model ID, embedding model, settings, hardware, date, scores, and latency.
- Any unmet target is reported honestly.
- No unverified feature is marked complete.

## Phase 9 — Packaging and handover

Tasks:
- Create a final meaningful Git checkpoint after tests, documentation, and packaging are verified.
- Create the downloadable ZIP with the repository's `.git` directory and complete local commit history included.
- Verify the archive contains `.git` and can expose the commit history when extracted; do not exclude `.git`.
- Confirm no Git remote is configured and nothing was pushed or uploaded.

Tasks:
- Add one-command or clearly documented startup instructions for Windows.
- Add tests and lint/type-check commands.
- Document LM Studio setup and model discovery.
- Document data directory, backups, reset procedure, and troubleshooting.
- Verify clean startup from a fresh environment.

Completion:
- Another user on the same machine can follow the README to start the application.
- Automated tests pass.
- Known limitations and future OCR/DOCX/XLSX work are documented.

## Git checkpoint policy

The coding agent must create milestone commits throughout implementation, not only at the end. Expected checkpoints should follow the actual work (project skeleton/configuration; schema/data layer; ingestion/extraction; retrieval and answer logic; API/integrations; UI; testing/fixes; final verified handover). Keep each commit focused, inspect staged diffs, run relevant tests, and use descriptive messages. Never commit secrets, private PDFs, model weights, caches, virtual environments, generated indexes, or unrelated user changes. Never use destructive/history-rewriting Git commands without explicit authorization. See the mandatory detailed rules in `AGENT_PROMPT.md`.

## Dependency order

```mermaid
flowchart TD
    A[Repository inspection] --> B[Configuration and skeleton]
    B --> C[Upload and persistence]
    C --> D[PDF extraction and chunking]
    D --> E[Embeddings and retrieval]
    E --> F[LM Studio answer generation]
    F --> G[Frontend integration]
    G --> H[Restart, deletion, recovery]
    H --> I[Evaluation and tuning]
    I --> J[Packaging and handover]
```

## Test strategy

- Unit tests: PDF validation, page iteration, chunk boundaries, page metadata, table fallback, citation validation, refusal policy, rank fusion, deletion.
- Integration tests: API upload/list/delete, SQLite persistence, FTS/vector retrieval, background job lifecycle.
- LLM-independent tests: use mocked embedding and chat clients for deterministic automated tests.
- Live smoke tests: verify LM Studio endpoint and manually evaluate a small fixed question set.
- Performance tests: use supplied PDFs and record per-stage timings on the target laptop.
- Regression tests: every discovered extraction or citation defect becomes a fixture/test.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Bonsai-27B inference is slow under long prompts | Keep evidence context small, serialize inference, measure token throughput. |
| 16 GB RAM is constrained | CPU embedding model with small footprint, bounded workers/batches, avoid duplicate LLM process. |
| Some PDFs are image-only | Explicitly report unsupported until OCR phase. |
| Multi-column or table layouts extract poorly | Preserve page-level fallback, test representative pages, document limitations. |
| Similarity search misses exact identifiers | Hybrid FTS + vector retrieval. |
| LLM fabricates page citations | Opaque evidence IDs; backend renders metadata and validates IDs. |
| Model/API incompatibility | Discover model list, configurable endpoint, health check and mock tests. |
| Deletion races with indexing | Persist job state, invalidation flag, transactional cleanup and final existence check. |
