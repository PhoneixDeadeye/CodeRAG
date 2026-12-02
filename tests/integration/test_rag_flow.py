import pytest
import os
from uuid import uuid4
from unittest.mock import MagicMock, patch
from qdrant_client import QdrantClient
from app.services import rag_engine, ingest

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.llms import LLM
from typing import Optional, List, Any


# --- Mocks ---
class MockEmbeddings(Embeddings):
    def embed_documents(self, texts):
        return [[0.1] * 768 for _ in texts]

    def embed_query(self, text):
        return [0.1] * 768


class MockLLM(LLM):
    def _call(
        self,
        prompt: str,
        stop: Optional[List[str]] = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> str:
        return "This is a mock answer based on the context."

    @property
    def _llm_type(self) -> str:
        return "mock"


@pytest.fixture
def mock_dependencies(tmp_path):
    import importlib

    importlib.reload(rag_engine)

    # Verify not mocked
    if isinstance(rag_engine.ConversationalRetrievalChain, MagicMock):
        print(
            "CRITICAL WARNING: ConversationalRetrievalChain is ALREADY mocked before patch!"
        )

    with (
        patch("app.services.rag_engine.get_embeddings", return_value=MockEmbeddings()),
        patch("app.services.rag_engine.get_llm", return_value=MockLLM()),
        patch(
            "app.services.rag_engine.get_qdrant_client",
            return_value=(
                QdrantClient(url=os.environ["CODERAG_TEST_QDRANT_URL"])
                if os.getenv("CODERAG_TEST_QDRANT_URL")
                else QdrantClient(":memory:")
            ),
        ),
        patch("app.services.rag_engine.get_cross_encoder", return_value=None),
        patch.object(rag_engine.settings, "DATA_DIR", str(tmp_path)),
    ):
        yield


async def test_guest_retrieval_returns_only_its_own_chunks(
    client, db_session, mock_dependencies
):
    from app.core.database import Repository
    from langchain_core.documents import Document

    vectors = rag_engine.get_qdrant_client()
    created = []
    try:
        owners = []
        for label in ("alpha", "beta"):
            token = (await client.post("/api/v1/guest/sessions")).json()["token"]
            header = {"X-Guest-Session-ID": token}
            with patch("app.api.routers.repos._start_background_ingestion"):
                result = await client.post(
                    "/api/v1/ingest",
                    headers=header,
                    json={"repo_url": "https://github.com/example/repo"},
                )
            repo = await db_session.get(Repository, result.json()["repo_id"])
            marker = f"unique_{label}_{uuid4().hex}"
            created.append(repo.id)
            rag_engine.create_vector_db(
                [Document(page_content=marker, metadata={"source": "fixture.py"})],
                repo.id,
            )
            repo.status = "ready"
            await db_session.commit()
            owners.append((header, repo.id, marker))
        for header, rid, marker in owners:
            answer = await client.post(
                "/api/v1/chat",
                headers=header,
                json={"query": "What does fixture.py contain?", "repo_id": rid},
            )
            assert answer.status_code == 200
            assert {
                doc["page_content"] for doc in answer.json()["source_documents"]
            } == {marker}
    finally:
        for rid in created:
            if vectors.collection_exists(rid):
                vectors.delete_collection(rid)
            rag_engine.clear_qa_chain_cache(rid)


def test_rag_ingest_and_query(tmp_path, mock_dependencies):
    """
    Test the full RAG pipeline:
    1. Create a dummy repo
    2. Ingest it (load -> chunk -> vector db)
    3. Query it (retrieve -> generate)
    """

    # 1. Setup Dummy Repo
    repo_dir = tmp_path / "test_repo"
    repo_dir.mkdir()

    # Create a Python file
    code_file = repo_dir / "main.py"
    code_file.write_text("""
def calculate_sum(a, b):
    \"\"\"Calculates the sum of two numbers.\"\"\"
    return a + b

class Calculator:
    def multiply(self, x, y):
        return x * y
""")

    # 2. Ingest
    collection_name = "test_collection"

    # Process files
    # Using existing utility to load from path
    texts = ingest.load_and_index_repo_from_path(str(repo_dir))
    assert len(texts) > 0, "Should have found documents"

    # Index into Vector DB
    rag_engine.create_vector_db(texts, collection_name)

    # 3. Query
    # Get QA Chain
    chain = rag_engine.get_qa_chain(collection_name)
    assert chain is not None, "QA Chain should be created"

    # Query logic (simulating chat)
    # The chain expects "question" and "chat_history"
    try:
        response = chain.invoke(
            {"question": "What does calculate_sum do?", "chat_history": []}
        )
    except Exception as e:
        pytest.fail(f"Chain invocation failed: {e}")

    # 4. Verify
    assert "answer" in response
    # Since we mocked the LLM to return a fixed string, we verify that.
    # In a real integration test with VCR or real LLM, we'd check content.
    # But wait, invoke returns a dict with answer.
    # The MockLLM returns a string. LangChain handles this.

    # Verify retrieval
    # Qdrant in memory should find matches if embeddings are uniform ([0.1]*768)
    # Cosine similarity will be 1.0 for all docs.
    if "source_documents" in response:
        assert len(response["source_documents"]) > 0
        found_main_py = False
        for doc in response["source_documents"]:
            # Need to handle path normalization
            if "main.py" in doc.metadata.get("source", ""):
                found_main_py = True
                break
        assert found_main_py, "Should have retrieved main.py"
    else:
        # If no source docs returned, something fundamental failed in retrieval
        pytest.fail("No source documents returned")
