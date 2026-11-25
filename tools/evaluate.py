"""Seed evaluation for Local PDF Intelligence.

Runs the supplied corpus and the questions from TEST_CASES.md. With --live it
uses the configured LM Studio endpoint; otherwise a deterministic grounded
mock is used, which measures retrieval and citation wiring, not LLM quality.
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.answer_service import AnswerService, NOT_FOUND
from src.chunker import Chunker
from src.config import Settings
from src.database import Database
from src.document_processor import DocumentProcessor
from src.embeddings import EmbeddingService
from src.llm_client import LLMClient
from src.pdf_extractor import PDFExtractor
from src.retrieval import RetrievalService

CORPUS = Path("data/pdfs")
LIVE = "--live" in sys.argv

QUESTIONS = [
    ("E-01", "What is the central claim of the voice-enabled scam-agent paper?",
     ["voice", "scam", "actions"], ["scammer-agent.pdf"]),
    ("E-02", "Which five browser-access tools did the scammer agents use?",
     ["get_html", "navigate", "click_element", "fill_element", "evaluate_javascript"], ["scammer-agent.pdf"]),
    ("E-03", "What overall success rate did the paper report across its scam experiments?",
     ["36", "20", "60"], ["scammer-agent.pdf"]),
    ("E-04", "How many actions and how much time did the bank-transfer scam take?",
     ["26", "183"], ["scammer-agent.pdf"]),
    ("E-05", "What are the five pillars of the Global Cooperation Barometer?",
     ["trade", "innovation", "climate", "health", "peace"], ["WEF_The_Global_Cooperation_Barometer_2024.pdf"]),
    ("E-06", "How many indicators does the Global Cooperation Barometer use and what years?",
     ["42", "2012", "2022", "2020"], ["WEF_The_Global_Cooperation_Barometer_2024.pdf"]),
    ("E-07", "What does the WEF report say about the five cooperation pillars' recent direction?",
     ["2023", "pandemic", "emissions", "2016"], ["WEF_The_Global_Cooperation_Barometer_2024.pdf"]),
    ("E-08", "How many tasks and studies make up CliniDSBench and how are tasks divided by language?",
     ["293", "39", "128", "165"], ["LLMs.pdf"]),
    ("E-09", "What were the reported first-attempt Pass@1 ranges for Easy, Medium and Hard Python tasks?",
     ["0.40", "0.80", "0.15", "0.05"], ["LLMs.pdf"]),
    ("E-10", "Which adaptation approach gave a substantial improvement and what was the effect?",
     ["chain", "thought", "60"], ["LLMs.pdf"]),
]

NEGATIVES = [
    "What is the current price of Bitcoin?",
    "What is the user's bank account number?",
    "What will the Global Cooperation Barometer report say in 2030?",
]


class GroundedMock:
    def complete(self, messages):
        prompt = messages[-1]["content"]
        excerpt = prompt.split("DOCUMENT EXCERPTS:")[-1].split("QUESTION:")[0]
        excerpt = excerpt.strip().splitlines()
        body = " ".join(excerpt[1:])[:400] if len(excerpt) > 1 else ""
        return f"Based on the supplied excerpt: {body} [S1]"


def _variants(keyword: str) -> list[str]:
    values = [keyword.lower()]
    if keyword.startswith("0."):
        number = str(round(float(keyword) * 100))
        values.extend([number, f"{number}%", f"{number} %"])
    return values


def _score_answer(text: str, keywords: list[str]) -> float:
    haystack = text.lower()
    matched = sum(
        any(v in haystack for v in _variants(keyword)) for keyword in keywords
    )
    return round(matched / max(1, len(keywords)), 2)


def main():
    import tempfile

    settings = Settings(
        data_dir=Path(tempfile.mkdtemp(prefix="pdf-intel-eval-")) / "pdfs",
        db_path=Path(tempfile.mkdtemp(prefix="pdf-intel-eval-db-")) / "app.db",
    )
    settings.ensure_directories()
    db = Database(settings.db_path)
    embedder = EmbeddingService(settings.embedding_model_name, settings.embedding_dimensions)
    processor = DocumentProcessor(
        db, PDFExtractor(), Chunker(settings.chunk_size_chars, settings.chunk_overlap_chars),
        embedder, settings,
    )
    retrieval = RetrievalService(db, embedder, settings.retrieval_top_k, settings.context_budget_chars)

    timings = {}
    started = time.perf_counter()
    for path in sorted(CORPUS.glob("*.pdf")):
        doc_start = time.perf_counter()
        prepared = processor.prepare(path, path.name)
        result = processor.index_document(prepared["document_id"])
        timings[path.name] = {
            "status": result["status"],
            "pages": result.get("page_count", 0),
            "chunks": result.get("chunk_count", 0),
            "seconds": round(time.perf_counter() - doc_start, 3),
        }
    timings["total_index_seconds"] = round(time.perf_counter() - started, 3)

    if LIVE:
        client = LLMClient(
            settings.lm_studio_base_url, settings.lm_studio_model_id,
            settings.lm_studio_timeout_seconds, settings.lm_studio_max_tokens,
        )
    else:
        client = GroundedMock()
    answers = AnswerService(client, settings.context_budget_chars)

    rows = []
    answer_scores = []
    citation_scores = []
    for qid, question, keywords, expected_files in QUESTIONS:
        q_start = time.perf_counter()
        evidence = retrieval.retrieve(question)
        retrieval_seconds = time.perf_counter() - q_start
        generation_start = time.perf_counter()
        result = answers.answer(question, evidence)
        generation_seconds = time.perf_counter() - generation_start
        total_seconds = time.perf_counter() - q_start

        haystack = " ".join(e["text"].lower() for e in evidence)
        grounded = all(k.lower() in haystack for k in keywords)
        files = {c["filename"] for c in result.citations}
        cite_score = 1.0 if any(f in files for f in expected_files) else (0.5 if files else 0.0)
        answer_score = _score_answer(result.answer, keywords)
        answer_scores.append(answer_score)
        citation_scores.append(cite_score)
        rows.append({
            "id": qid,
            "question": question,
            "answer_score": answer_score,
            "citation_score": cite_score,
            "grounded_in_evidence": grounded,
            "answer": result.answer,
            "retrieval_seconds": round(retrieval_seconds, 3),
            "generation_seconds": round(generation_seconds, 3),
            "total_seconds": round(total_seconds, 3),
            "evidence_chunks": len(evidence),
            "cited_files": sorted(files),
        })

    refusals = []
    for question in NEGATIVES:
        evidence = retrieval.retrieve(question)
        result = answers.answer(question, evidence)
        refusals.append({
            "question": question,
            "evidence_chunks": len(evidence),
            "refused_or_cautious": result.not_found or NOT_FOUND.lower() in result.answer.lower(),
        })

    report = {
        "mode": "live" if LIVE else "mock",
        "model": settings.lm_studio_model_id,
        "embedding": embedder.model_name,
        "indexing": timings,
        "answer_correctness": sum(answer_scores),
        "citation_correctness": sum(citation_scores),
        "total": len(QUESTIONS),
        "questions": rows,
        "negative_questions": refusals,
        "notes": (
            "Mock mode measures retrieval grounding and citation wiring, not LLM answer quality."
            if not LIVE else "Live mode used the configured LM Studio endpoint."
        ),
    }
    Path("eval_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "mode": report["mode"],
        "answer_correctness": report["answer_correctness"],
        "citation_correctness": report["citation_correctness"],
        "total": report["total"],
        "indexing": report["indexing"],
        "negative_refusals": sum(r["refused_or_cautious"] for r in refusals),
    }, indent=2))


if __name__ == "__main__":
    main()
