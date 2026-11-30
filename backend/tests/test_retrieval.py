from app.retrieval import BM25Retriever, Retriever, get_retriever
from app.retrieval.chunking import load_policy_chunks, tokenize


def test_policies_are_chunked_by_heading() -> None:
    chunks = load_policy_chunks()
    documents = {chunk.document for chunk in chunks}
    assert "returns" in documents
    assert "address_changes" in documents
    assert any(chunk.section.lower() == "return window" for chunk in chunks)


def test_bm25_retriever_satisfies_protocol() -> None:
    retriever: Retriever = BM25Retriever()
    hits = retriever.retrieve("can I return a hoodie after delivery", top_k=3)
    assert hits
    assert "returns" in {hit.document for hit in hits}
    assert hits[0].text
    assert hits[0].score > 0


def test_address_change_query_hits_address_policy() -> None:
    hits = BM25Retriever().retrieve("change my shipping address before it ships", top_k=3)
    docs = [hit.document for hit in hits]
    assert "address_changes" in docs


def test_empty_query_returns_nothing() -> None:
    assert BM25Retriever().retrieve("   ") == []
    assert tokenize("") == []


def test_get_retriever_is_singleton() -> None:
    assert get_retriever() is get_retriever()
