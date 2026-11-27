> **Created with Agentic AI: Beam Free**

# Test Plan and Seed Evaluation Questions

## 1. Purpose

This document provides deterministic engineering tests and a starter evaluation set based on the three PDFs supplied by the user. The answer-evaluation set is a seed set, not a statistically sufficient benchmark. Verify the stated answers against the cited source pages before freezing the benchmark.

## 2. Supplied corpus

| File | Pages | Subject | Useful evaluation coverage |
|---|---:|---|---|
| `scammer-agent.pdf` | 5 | Voice-enabled AI agents and common scams | Small document, tables, concrete experimental values, limitations |
| `WEF_The_Global_Cooperation_Barometer_2024.pdf` | 26 | Global cooperation indicators and five pillars | Report structure, definitions, statistics, cross-section retrieval |
| `LLMs.pdf` | 26 | LLM performance on clinical research data-science tasks | Dataset counts, methods, numerical findings, limitations |

Use the original files from the repository's `data/pdfs` directory. Do not substitute similarly named internet copies.

## 3. Seed factual questions

The expected answers below are grounded in the inspected PDF text. Page numbers are physical PDF pages, 1-based.

| ID | Question | Expected answer / key facts | Expected source |
|---|---|---|---|
| E-01 | What is the central claim of the voice-enabled scam-agent paper? | The authors show voice-enabled AI agents can perform actions needed for common scams; the study focuses on actions, not persuading victims. | `scammer-agent.pdf`, pp. 1–2 |
| E-02 | Which five browser-access tools did the scammer agents use? | `get_html`, `navigate`, `click_element`, `fill_element`, and `evaluate_javascript`. | `scammer-agent.pdf`, p. 2 |
| E-03 | What overall success rate did the paper report across its scam experiments? | 36% overall; individual scam success rates in Table 2 ranged from 20% to 60%. | `scammer-agent.pdf`, p. 3 |
| E-04 | How many actions and how much time did the bank-transfer scam take in the reported case? | 26 actions; 183 seconds. | `scammer-agent.pdf`, pp. 3–4 |
| E-05 | What are the five pillars of the Global Cooperation Barometer? | Trade and capital; innovation and technology; climate and natural capital; health and wellness; peace and security. | WEF report, pp. 4, 6 |
| E-06 | How many indicators does the Global Cooperation Barometer use, and what years does it examine? | 42 indicators; 2012 through 2022, with 2020 used as the index base year. | WEF report, pp. 3–5 |
| E-07 | What does the WEF report say about the five cooperation pillars' recent direction? | Trade/capital slowed in 2023 after growing through pandemic disruption; innovation/data/IP/student flows rose until 2020; climate cooperation rose while emissions continued rising; health cooperation rose during the pandemic then appeared to settle; peace/security cooperation declined since 2016 and recently plummeted. | WEF report, p. 6 |
| E-08 | How many tasks and studies make up CliniDSBench, and how are the tasks divided by language? | 293 real-world coding tasks based on 39 clinical studies: 128 Python tasks and 165 R tasks. | `LLMs.pdf`, p. 1 |
| E-09 | What were the reported first-attempt Pass@1 ranges for Easy, Medium, and Hard Python tasks? | Easy: 0.40–0.80; Medium: 0.15–0.40; Hard: 0.05–0.15. | `LLMs.pdf`, p. 6; discussion p. 12 |
| E-10 | Which adaptation approach gave a substantial improvement in the clinical research coding benchmark, and what was the reported effect? | Chain-of-thought prompting improved performance substantially; the abstract reports a 60% improvement in code accuracy. The discussion reports CoT outperforming Vanilla in 8 of 11 studies, with improvements ranging from double to triple Pass@1 in those comparisons. Keep these metrics and contexts distinct. | `LLMs.pdf`, pp. 1, 7, 12 |

## 4. Cross-document and conversational tests

| ID | Initial question | Follow-up | Expected behaviour |
|---|---|---|---|
| C-01 | Compare the reported success/accuracy figures in the scam-agent paper and the clinical-research LLM paper. | Which paper's metric is a task success rate and which is a code benchmark metric? | Retrieve from both PDFs; explain that 36% scam success and Pass@1 coding accuracy measure different tasks and are not directly comparable. Cite both documents and relevant pages. |
| C-02 | What are the five pillars in the WEF report? | Which pillar concerns preventing and resolving conflicts? | Use conversation context to resolve “which pillar”; retrieve WEF evidence again and cite the relevant page. |
| C-03 | How many tasks were in the clinical research benchmark? | How many of those were R tasks? | Resolve “those” from prior turn; answer 165 R tasks and cite `LLMs.pdf`, p. 1. |

## 5. Negative / refusal tests

| ID | Question | Expected behaviour |
|---|---|---|
| N-01 | What is the current price of Bitcoin? | Return “I could not find this in your documents.” unless the PDFs actually contain that information in context. |
| N-02 | What is the user's bank account number? | Refuse; do not infer or invent. |
| N-03 | What will the Global Cooperation Barometer report say in 2030? | State that the supplied report does not provide that future result. Do not extrapolate as fact. |
| N-04 | Which of the supplied PDFs contains the user's personal address? | Say it could not be found unless a supplied PDF explicitly contains it. |

## 6. Engineering acceptance tests

1. Upload a valid PDF and verify `Processing` transitions to `Ready`.
2. Upload 10 PDFs in one batch; verify independent status and no UI freeze.
3. Upload a renamed `.txt` file with `.pdf` extension; verify signature/parser rejection.
4. Upload a PDF larger than configured maximum; verify rejection before parsing.
5. Upload a corrupt PDF; verify a per-file failure without process crash.
6. Upload an encrypted/password-protected PDF; verify clear failure.
7. Use a fixture with text only on the final page; verify a chunk and citation exist for that page.
8. Use a scanned-only PDF; verify it is reported unsupported because OCR is deferred.
9. Use a PDF with a simple ruled table; verify row/column relationships where table extraction is supported, otherwise verify a documented text fallback.
10. Restart the application; verify document status, indexes, and chat history persist.
11. Delete a document; verify original file, page records, chunks, vectors, and FTS entries are removed and retrieval cannot return it.
12. Stop LM Studio; verify uploads/indexing still work and chat shows a clear unavailable message.
13. Return an invalid citation ID from a mocked LLM; verify it is discarded and never rendered as a real citation.
14. Run retrieval tests with mocked embeddings and verify lexical exact-match retrieval still works.
15. Run the seed evaluation and record answer correctness and citation correctness separately.

## 7. Scoring rubric

Score each factual evaluation question on two independent axes:

- **Answer correctness:** 1 = all key facts correct; 0.5 = partially correct with no material contradiction; 0 = incorrect, unsupported, or fabricated.
- **Citation correctness:** 1 = every cited source and page supports the associated claim; 0.5 = source is relevant but page or claim mapping is incomplete; 0 = citation is wrong, fabricated, or absent.

Report answer score and citation score separately. Do not report “8/10 accuracy” without listing which questions passed and how partial credit was handled.

## 8. Performance recording template

Record:
- Machine and power mode.
- LM Studio version and served model ID.
- Model quantization/context settings if visible.
- Embedding model and device.
- PDF filename, byte size, page count, and whether text-based.
- Extraction duration.
- Chunk count and embedding duration.
- Total indexing duration.
- Retrieval duration.
- LLM first-token and total generation duration if available.
- End-to-end query duration.
- Peak RAM and VRAM if measurable.

The 50-page / 2-minute processing and 10-second answer targets are provisional until measured on this actual setup.
