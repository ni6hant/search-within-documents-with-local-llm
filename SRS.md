> **Created with Agentic AI: Beam Free**

# Software Requirements Specification (SRS)

## 1. Purpose and source of truth

This specification defines the first release of Local PDF Intelligence. Confirmed user decisions take precedence over optional recommendations. Where a detail is not specified, the assumption is labelled.

## 2. Product scope

A single-user, local Windows application for uploading text-based PDFs, searching their contents, and asking questions answered by a locally hosted LLM through LM Studio.

### Out of scope for this release
- OCR/scanned-PDF extraction.
- DOCX, XLSX, and other formats.
- Multi-user accounts, authentication, cloud hosting, remote access.
- Printed page-label interpretation and guaranteed PDF viewer deep-linking.
- Image/chart interpretation and advanced table reasoning.

## 3. User profile and environment

- User: one local operator.
- OS: Windows 10 64-bit.
- Python runtime: Python 3.15.2, already installed and available through the `python` command on PATH. The implementation must validate dependency compatibility with this exact runtime; changing Python versions requires user approval.
- Hardware target: Intel Core i7-14700HX, RTX 4060 Laptop GPU (8 GB VRAM), 16 GB RAM.
- Answer model: `prism-ml/bonsai-27b`, already hosted by LM Studio at `http://127.0.0.1:1234`.
- API base URL expected for OpenAI-compatible calls: `http://127.0.0.1:1234/v1`; verify against the installed LM Studio version and provide a configurable override.
- Embedding model: separate, small local model; CPU inference is the default to avoid VRAM contention. The exact model must be configurable and its first-use download disclosed.

## 4. Functional requirements

### Upload and document lifecycle

| ID | Requirement | Priority |
|---|---|---|
| FR-001 | The application shall accept PDF files only in the initial release. | Must |
| FR-002 | The application shall allow selecting and submitting at least 10 PDFs in one upload batch. | Must |
| FR-003 | The application shall enforce a configurable maximum file size, initially 20 MiB per PDF. | Must |
| FR-004 | The application shall validate extension, MIME type where available, and PDF file signature; extension alone is insufficient. | Must |
| FR-005 | The application shall reject unsupported, malformed, empty, or non-PDF files with a clear user-facing error. | Must |
| FR-006 | The application shall assign each accepted document a stable internal ID and store the original file under an application-managed data directory. | Must |
| FR-007 | The application shall show document name, size, upload time, status, and processing error when applicable. | Must |
| FR-008 | Document status shall include at least `Processing`, `Ready`, and `Failed`. | Must |
| FR-009 | Processing shall run in a background worker so upload and UI interactions remain responsive. | Must |
| FR-010 | The application shall persist original documents and derived indexes across application restarts. | Must |
| FR-011 | The application shall allow a user to delete a document. | Must |
| FR-012 | Deletion shall remove or transactionally mark for removal the original file, page text, chunks, embeddings, FTS records, and document metadata. Deleted documents shall not be retrievable. | Must |
| FR-013 | The application shall prevent duplicate indexing when the same file is uploaded again, using a content hash or an explicitly documented duplicate policy. | Should |

### PDF extraction and indexing

| ID | Requirement | Priority |
|---|---|---|
| FR-014 | The extractor shall iterate every PDF page, including the final page, and use 1-based physical page numbers in stored metadata and UI citations. | Must |
| FR-015 | The extractor shall preserve page boundaries and associate every extracted text segment with its source document and physical page number. | Must |
| FR-016 | The application shall detect PDFs/pages with no extractable text and mark them as unsupported in this release, explaining that OCR is not yet implemented. | Must |
| FR-017 | The application shall extract text in reading order as far as the selected PDF library supports; extraction limitations shall be logged. | Must |
| FR-018 | Where reliable table extraction is available, the application should preserve table rows and columns in a structured text representation while retaining the source page. If extraction is uncertain, retain page text and do not invent cell relationships. | Should |
| FR-019 | The application shall create overlapping chunks without crossing page boundaries by default, preserving document ID, filename, page number, chunk index, and source excerpt. | Must |
| FR-020 | The application shall generate and persist embeddings for chunks using a separate local embedding model. | Must |
| FR-021 | The application shall build a lexical index for chunks to complement semantic retrieval. | Should |
| FR-022 | The application shall support re-indexing after an embedding model or chunking configuration change, without losing original PDFs. | Should |

### Question answering and retrieval

| ID | Requirement | Priority |
|---|---|---|
| FR-023 | The user shall be able to ask natural-language questions across all `Ready` documents. | Must |
| FR-024 | The user should be able to restrict a question to selected documents. | Should |
| FR-025 | The retriever shall return evidence passages with stable source IDs, document names, and physical page numbers. | Must |
| FR-026 | The answer service shall send only retrieved evidence and relevant conversation context to LM Studio, within a configurable context budget. | Must |
| FR-027 | The answer service shall instruct the LLM to answer only from supplied evidence and to state that the information could not be found when evidence is insufficient. | Must |
| FR-028 | The application shall validate every returned citation ID against the evidence supplied for that answer. | Must |
| FR-029 | The application shall render source document names and physical page numbers from application metadata, not trust free-form model-generated page references. | Must |
| FR-030 | The application shall provide an expandable or clickable source view showing the exact retrieved excerpt. | Must |
| FR-031 | The application shall support follow-up questions using the active conversation history, while retrieving fresh evidence for each substantive question. | Must |
| FR-032 | The application shall maintain chat history during the active session and persist it across application restarts. | Must |
| FR-033 | The application shall distinguish a question with no supporting evidence from a backend/model failure. | Must |
| FR-034 | The application shall not claim that an answer is factually verified merely because the LLM returned it. | Must |

### Runtime, configuration, and diagnostics

| ID | Requirement | Priority |
|---|---|---|
| FR-035 | The application shall connect to the existing LM Studio server at a configurable base URL, defaulting to `http://127.0.0.1:1234/v1`. | Must |
| FR-036 | The application shall provide an LM Studio connectivity/model availability check and a useful error if the server is unavailable or no model is loaded. | Must |
| FR-037 | The application shall serialize LLM generation requests by default to avoid competing requests on the constrained local machine. | Must |
| FR-038 | The application shall expose configurable upload, worker, retrieval, chunking, and generation limits. | Must |
| FR-039 | The application shall log processing and inference failures without logging full sensitive document contents by default. | Must |
| FR-040 | The application shall provide a health/status view for backend, storage, embedding model, and LM Studio connectivity. | Should |

## 5. Non-functional requirements

- **NFR-001 Resource use:** Must run on the stated laptop for the supplied test corpus. Avoid loading a second copy of the 27B answer model. Keep embedding inference on CPU by default.
- **NFR-002 Responsiveness:** Upload and chat UI operations must remain responsive while indexing runs in the background.
- **NFR-003 Reliability:** A failed document must not crash the application or prevent other files in the same batch from processing.
- **NFR-004 Persistence:** Documents, indexes, and chat history must survive a normal application restart.
- **NFR-005 Privacy:** Document content and questions must remain on localhost; no external LLM or document-processing API calls.
- **NFR-006 Security:** Bind the server to loopback by default. Validate file signatures, generate safe storage names, prevent path traversal, and enforce file-size limits.
- **NFR-007 Maintainability:** Keep extraction, chunking, embedding, retrieval, LLM client, persistence, and UI concerns separated.
- **NFR-008 Observability:** Log per-document page count, extracted character count, chunk count, processing duration, and failure reason.
- **NFR-009 Testability:** Core extraction, retrieval, citation, deletion, and refusal logic must be testable without calling the live LLM.
- **NFR-010 Graceful degradation:** If LM Studio is unavailable, document upload/indexing and document browsing should still work; answering should show a clear service-unavailable message.
- **NFR-011 Bounded concurrency:** Use a small configurable worker count (default 1) for PDF indexing and a single inference queue by default.
- **NFR-012 Data integrity:** Database operations for document indexing/deletion must be consistent and recoverable after interruption.

## 6. User workflows

### Workflow A: Upload and index
1. User selects one or more PDFs.
2. Frontend displays selected filenames and sizes.
3. Backend validates each file independently.
4. Accepted files are stored using generated internal names, not user-supplied paths.
5. Each accepted document enters `Processing`.
6. Worker extracts all pages, checks for extractable text, chunks content, generates embeddings, and writes index records.
7. Document becomes `Ready`, or `Failed` with a clear reason.
8. User can inspect status and retry failed processing where appropriate.

### Workflow B: Ask a question
1. User opens or creates a chat.
2. User asks a question, optionally selecting documents.
3. Application resolves conversational references using recent chat turns, without treating prior assistant claims as evidence.
4. Retriever searches eligible ready-document chunks.
5. Evidence is ranked and deduplicated; a bounded set is selected.
6. If evidence is inadequate, application returns the configured not-found response without asking the LLM to guess.
7. Otherwise, application sends evidence and instructions to LM Studio.
8. Application validates citation IDs and renders answer plus source document/page references.
9. Clicking a source shows the exact excerpt and page number.

### Workflow C: Restart
1. User closes and restarts the application.
2. Application reconnects to SQLite and reloads persistent metadata/indexes.
3. Documents previously marked `Ready` remain available.
4. Jobs interrupted while `Processing` are recovered or marked `Failed` with a retry option.
5. Chat sessions and messages remain available.

### Workflow D: Delete
1. User requests deletion and confirms.
2. Application marks the document unavailable to retrieval immediately.
3. Original file and all dependent database/index records are removed.
4. UI removes the document from the library.
5. Subsequent searches and answers cannot cite the deleted document.

## 7. Inputs and outputs

### Inputs
- PDF files, initially maximum 20 MiB each.
- Natural-language user questions.
- Optional document filters.
- Conversation history.
- Local configuration: LM Studio URL/model, embedding model, limits, storage path.

### Outputs
- Document status and processing errors.
- Extracted page text and indexed chunks (internal).
- Natural-language answer or explicit insufficient-evidence response.
- Citations containing source filename, physical PDF page number, and excerpt.
- Persistent chat history and diagnostic logs.

## 8. Business rules and validation

- Only PDF is accepted in this release.
- Physical PDF page numbering is 1-based and independent of printed labels inside the document.
- A PDF that contains no extractable text is not considered successfully indexed; report OCR as a future capability.
- Only `Ready` documents are eligible for retrieval.
- A citation must point to a chunk actually included in the evidence context for the answer.
- If no adequate evidence is retrieved, return exactly or substantially: **“I could not find this in your documents.”**
- Do not fabricate page numbers, filenames, quotes, or document facts.
- Conversation history may help interpret follow-up questions but must not substitute for document evidence.

## 9. Error handling

| Condition | Expected behaviour |
|---|---|
| Unsupported extension/signature | Reject file with supported-format message |
| File exceeds limit | Reject file and show actual/allowed size |
| Corrupt or encrypted/password-protected PDF | Mark only that file `Failed`; show actionable error |
| PDF has no extractable text | Mark `Failed` or `Unsupported` with OCR-not-included explanation |
| Extraction error on one page | Record page-level error; do not silently claim complete extraction |
| Embedding model unavailable | Keep original file; mark indexing failed and explain model setup |
| LM Studio unavailable | Keep document library usable; disable/fail chat gracefully |
| Model ID invalid/no model loaded | Show model discovery/configuration guidance |
| LLM timeout or malformed response | Show retryable error; do not display fabricated success |
| Database or disk error | Stop affected operation safely and log details |
| Delete during processing | Cancel/obsolete job and ensure no deleted content is re-indexed |

## 10. Acceptance criteria

- **AC-001:** A valid text-based PDF can be uploaded and reaches `Ready`.
- **AC-002:** At least 10 PDFs can be selected in one batch; each receives an independent result/status.
- **AC-003:** A PDF over 20 MiB is rejected by default; the limit is configurable.
- **AC-004:** Renamed non-PDF files and unsupported formats are rejected by signature/content validation.
- **AC-005:** Document list displays filename and status.
- **AC-006:** A fixture with text on its final page yields a retrievable chunk cited to that final physical page.
- **AC-007:** A PDF with a known table is extracted into a representation that preserves row/column associations where the library can detect it; fallback behaviour is documented and tested.
- **AC-008:** OCR is not required for this release. A scanned-only PDF is clearly reported as unsupported rather than indexed as an empty successful document.
- **AC-009:** On the supplied corpus, processing completes without application crash and reports per-document timings. The original 50-page/2-minute target is a benchmark goal, not a guaranteed acceptance threshold until measured on the actual machine.
- **AC-010:** A versioned evaluation set of at least 10 questions across the supplied PDFs is run. Report exact-match/semantic correctness and citation correctness separately; 8/10 is a target, not a claim before evaluation.
- **AC-011:** Answers are concise and evidence-grounded.
- **AC-012:** An out-of-corpus question returns the not-found response when no supporting evidence is retrieved.
- **AC-013:** A question requiring evidence from two documents can cite both when both are genuinely relevant.
- **AC-014:** A follow-up such as “What about the second study?” is interpreted using chat context and retrieves document evidence again.
- **AC-015:** Query latency is measured end-to-end, including retrieval and LLM generation. The 10-second goal is provisional and hardware/model-dependent.
- **AC-016:** Every displayed citation contains the correct source filename and physical PDF page.
- **AC-017:** Citations expose the exact excerpt used.
- **AC-018:** Clicking a citation opens a source-detail view for that excerpt and page.
- **AC-019:** After deletion, the document and its chunks are absent from subsequent retrieval.
- **AC-020:** Chat history survives application restart.
- **AC-021:** Corrupt and password-protected PDFs fail gracefully without crashing the application.
- **AC-022:** Restarting the app does not trigger unnecessary re-indexing of unchanged ready documents.

## 11. Assumptions and open limitations

- Single user, local-only operation, and loopback binding are confirmed working assumptions.
- Persistence across restarts is accepted as the initial behaviour.
- OCR is deliberately deferred.
- DOCX/XLSX are deliberately deferred.
- Page citations refer to physical PDF page positions, not printed labels or roman-numeral front matter.
- The exact LM Studio API model identifier and model context limit must be discovered at runtime or set in configuration.
- The 20 MiB upload limit is per file. A 10-file batch may therefore total up to approximately 200 MiB; streaming-to-disk and bounded processing are required.
- Performance and answer accuracy must be measured on the target machine and supplied PDFs before being advertised as achieved.
