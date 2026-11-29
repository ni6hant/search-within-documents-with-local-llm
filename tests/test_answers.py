"""Grounded answer tests with a mocked LM Studio client."""

from src.answer_service import NOT_FOUND, AnswerService
from src.llm_client import LLMClientError


class FakeClient:
    def __init__(self, reply):
        self.reply = reply
        self.messages = None

    def complete(self, messages, cancel_event=None):
        self.messages = messages
        return self.reply


def evidence():
    return [
        {
            "source_id": "S1", "chunk_id": 11, "document_id": 1,
            "original_name": "paper-a.pdf", "page_number": 2,
            "text": "The reported success rate was 36 percent.",
        },
        {
            "source_id": "S2", "chunk_id": 12, "document_id": 2,
            "original_name": "paper-b.pdf", "page_number": 6,
            "text": "Easy tasks scored between 0.40 and 0.80.",
        },
    ]


def test_citation_validated_and_metadata_from_backend():
    service = AnswerService(FakeClient("The rate was 36% [S1]."))
    result = service.answer("What was the rate?", evidence())
    assert result.not_found is False
    assert len(result.citations) == 1
    citation = result.citations[0]
    assert citation["filename"] == "paper-a.pdf"
    assert citation["page_number"] == 2
    assert citation["excerpt"] == "The reported success rate was 36 percent."


def test_invalid_citation_ids_are_discarded():
    service = AnswerService(FakeClient("Answer [S1] and [S99] and [S7]."))
    result = service.answer("q", evidence())
    assert [c["source_id"] for c in result.citations] == ["S1"]


def test_no_evidence_returns_not_found_without_calling_llm():
    client = FakeClient("some answer")
    result = AnswerService(client).answer("Bitcoin price?", [])
    assert result.not_found is True
    assert result.answer == NOT_FOUND
    assert client.messages is None


def test_model_refusal_is_preserved():
    service = AnswerService(FakeClient(NOT_FOUND))
    result = service.answer("unknown", evidence())
    assert result.not_found is True
    assert result.citations == []


def test_service_error_distinguished_from_no_evidence():
    class Broken:
        def complete(self, messages, cancel_event=None):
            raise LLMClientError("offline")

    result = AnswerService(Broken()).answer("q", evidence())
    assert result.service_error == "offline"
    assert not result.not_found
    assert "unavailable" in result.answer.lower()


def test_history_included_but_not_treated_as_evidence():
    client = FakeClient("It was 36% [S1].")
    history = [
        {"role": "user", "content": "What was the success rate?"},
        {"role": "assistant", "content": "36 percent"},
    ]
    AnswerService(client).answer("Was it higher in the second study?", evidence(), history)
    prompt = client.messages[-1]["content"]
    assert "CONVERSATION CONTEXT" in prompt
    assert "36 percent" in prompt
    assert "DOCUMENT EXCERPTS" in prompt


def test_prompt_contains_only_supplied_source_ids():
    client = FakeClient("[S1]")
    AnswerService(client).answer("q", evidence())
    prompt = client.messages[-1]["content"]
    assert "[S1]" in prompt and "[S2]" in prompt
    assert "S99" not in prompt
