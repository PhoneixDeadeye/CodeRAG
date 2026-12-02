from unittest.mock import Mock

import pytest
from langchain_core.documents import Document
from qdrant_client import QdrantClient, models

from app.services import rag_engine


def test_changed_model_preserves_old_collection_and_sparse_index(tmp_path, monkeypatch):
    client = QdrantClient(":memory:")
    client.create_collection(
        "owned",
        vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE),
        metadata={"embedding_model": "google/previous", "embedding_dimension": 2},
    )
    sparse = tmp_path / "bm25_owned.json"
    sparse.write_text("original", encoding="utf8")
    embeddings = Mock()
    embeddings.embed_query.return_value = [0.1, 0.2]
    monkeypatch.setattr(rag_engine, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(rag_engine, "get_qdrant_client", lambda: client)
    monkeypatch.setattr(rag_engine.settings, "DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="re-index"):
        rag_engine.create_vector_db([Document(page_content="changed")], "owned")
    assert (
        client.get_collection("owned").config.metadata["embedding_model"]
        == "google/previous"
    )
    assert sparse.read_text(encoding="utf8") == "original"
    with pytest.raises(ValueError, match="re-index"):
        rag_engine.get_qa_chain("owned")


def test_exhausted_embedding_retries_raise(tmp_path, monkeypatch):
    client = QdrantClient(":memory:")
    embeddings = Mock()
    embeddings.embed_query.return_value = [0.1, 0.2]
    store = Mock()
    store.return_value.add_documents.side_effect = RuntimeError("rate limit")
    monkeypatch.setattr(rag_engine, "QdrantVectorStore", store)
    monkeypatch.setattr(rag_engine, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(rag_engine, "get_qdrant_client", lambda: client)
    monkeypatch.setattr(rag_engine.time, "sleep", lambda _: None)
    monkeypatch.setattr(rag_engine.settings, "DATA_DIR", str(tmp_path))
    with pytest.raises(RuntimeError, match="rate limit"):
        rag_engine.create_vector_db([Document(page_content="test")], "owned")
    assert store.return_value.add_documents.call_count == 3
