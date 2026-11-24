# Local PDF Intelligence

A single-user, local-first Retrieval-Augmented Generation (RAG) application for asking natural-language questions across a persistent collection of PDF documents.

## Project status

This package specifies the **initial PDF-only release**. It is designed for one Windows laptop and uses an existing LM Studio server for answer generation. OCR, DOCX, XLSX, cloud deployment, authentication, and multi-user support are explicitly deferred.

## Problem

Finding precise information across several PDFs is time-consuming. The application should extract and index PDF text, retrieve relevant passages for a question, and use a local LLM to produce a concise answer with verifiable document and page references.

## Objectives

- Upload multiple PDF files and process them without blocking the user interface.
- Persist original files, extracted text, chunks, embeddings, and document metadata across restarts.
- Search across all ready documents, with the option to restrict a query to selected documents.
- Answer questions using retrieved passages and the configured local LLM.
- Show the source document name and physical PDF page number for each cited passage.
- Decline to answer when retrieved evidence is insufficient.
- Delete a document and all derived data so it cannot appear in future retrieval.
- Run on the user's current Windows laptop without requiring cloud services.

## Initial scope

### Included
- PDF upload and validation.
- Multiple-file selection; target at least 10 files per upload batch.
- Configurable per-file size limit, initially 20 MiB.
- Background processing and document status (`Processing`, `Ready`, `Failed`).
- Text extraction from text-based PDFs, including the final page.
- Page-aware chunking, embeddings, hybrid lexical/semantic retrieval.
- Local LLM answer generation through LM Studio's OpenAI-compatible API.
- Document-name and physical-page citations.
- Persistent document library and chat history.
- Document deletion, graceful error handling, logs, and automated tests.

### Explicitly deferred
- OCR and scanned-PDF support. Scanned pages with no extractable text must be reported clearly as unsupported in this release, not silently indexed as empty.
- DOCX and XLSX.
- Roman-numeral/printed page-label interpretation. Citations use physical PDF page positions (1-based).
- Image, diagram, handwriting, and complex visual-table understanding.
- Multi-user access, authentication, cloud hosting, remote access, and collaboration.
- Automatic mathematical analysis over tables. Extracted table text may be searchable, but computed spreadsheet-like analysis is out of scope.

## Target user and environment

- One local user on **Windows 10 64-bit**. Treat Windows 10 as the deployment target; do not assume Linux, WSL, or macOS.
- **Python 3.15.2 is already installed and available on `PATH`**. Use the existing `python` command and verify that it resolves to Python 3.15.2 before creating the virtual environment. Do not default to `python3`, do not install another Python version, and do not silently switch interpreters. If a required dependency does not yet support Python 3.15.2, report the exact incompatibility and ask before proposing another interpreter.
- Use Windows PowerShell-compatible commands. Run commands as separate lines; do not chain commands with `&&` (which is not supported by Windows PowerShell 5.1). Avoid Bash/Linux command syntax and do not assume WSL is installed.
- Intel Core i7-14700HX, NVIDIA RTX 4060 Laptop GPU with 8 GB VRAM, 16 GB system RAM.
- Existing `prism-ml/bonsai-27b` model served by LM Studio at `http://127.0.0.1:1234`.
- The model is already loaded/offloaded as configured by the user. The application must reuse that server and must not download or launch a second copy of the answer model.

The actual LM Studio model identifier should be discovered from `GET http://127.0.0.1:1234/v1/models` or configured by the user. Do not assume the display name is the API model ID.

## High-level architecture

1. A local browser UI sends uploads and chat requests to a local backend.
2. The backend validates and stores PDFs, then schedules background extraction and indexing.
3. A PDF processor extracts text page by page and preserves physical page metadata.
4. A chunker creates overlapping, page-aware passages. An embedding model runs locally on CPU by default to avoid competing with the already-loaded LLM for VRAM.
5. SQLite stores document metadata, page text, chunks, embeddings, chat sessions, and messages. SQLite FTS5 provides lexical retrieval; vector similarity provides semantic retrieval.
6. The retriever combines lexical and semantic candidates, then assembles a bounded evidence context.
7. The answer service calls the existing LM Studio chat-completions endpoint and requires citations to refer only to supplied evidence.
8. The UI renders the answer with clickable source references that reveal the cited excerpt and page.

## Key design principles

- Local-first: no document content is sent to an external service.
- Evidence before generation: the LLM receives retrieved excerpts with stable source IDs and page metadata.
- Citations are application-controlled metadata, not model-invented strings.
- Bounded resource use: background work, limited worker concurrency, upload limits, and one-at-a-time LLM requests by default.
- Honest limitations: no OCR in this release; no unsupported claims of accuracy or speed.
- Replaceable components: PDF extraction, embeddings, retrieval, and LLM access are isolated behind interfaces.

## Running the project

The implementation agent must provide exact Windows setup and run instructions after inspecting the repository. At minimum, the finished project should include:
- a documented Python 3.15.2 environment setup using the existing `python` command,
- a configuration example,
- a command to start the backend and frontend,
- a health check for the LM Studio connection,
- a test command,
- and troubleshooting instructions.

Do not commit uploaded PDFs, model weights, API credentials, virtual environments, or generated indexes to source control.

## Local Git history and handover archive

The implementation agent must maintain a private, local Git repository and create meaningful milestone commits throughout development. It must preserve any repository and user changes already present, must not configure a remote or push/upload anything, and must include the `.git` directory and complete local commit history in the final downloadable project ZIP. Secrets, private PDFs, model weights, caches, and generated runtime data must remain excluded. See the mandatory rules in `AGENT_PROMPT.md`.

## Acceptance overview

The implementation is complete when the acceptance criteria in [SRS.md](SRS.md) pass, the tests in [TEST_CASES.md](TEST_CASES.md) are runnable, and the limitations are accurately documented.
