import os
import time
import logging
import json
import tempfile
from uuid import NAMESPACE_URL, uuid5
import asyncio
import httpx
from typing import List, Optional, Any, Dict
from app.services import llm_config
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from qdrant_client.http import models
from langchain.chains import ConversationalRetrievalChain
from langchain.memory import ConversationBufferWindowMemory
from langchain_core.prompts import PromptTemplate
from langchain_core.documents import Document

# --- Retrieval & Reranking ---
from langchain_community.retrievers import BM25Retriever
from langchain.retrievers import EnsembleRetriever, ContextualCompressionRetriever
from langchain.retrievers.document_compressors import CrossEncoderReranker
from langchain_community.cross_encoders import HuggingFaceCrossEncoder
from langchain_core.retrievers import BaseRetriever

# --- Configuration ---
from app.core.config import settings
from cachetools import TTLCache

# Use central logging configuration
logger = logging.getLogger(__name__)

# Validate API Key
if not settings.GOOGLE_API_KEY:
    logger.warning(
        "[WARNING] GOOGLE_API_KEY not found in environment variables. AI features will be disabled."
    )
else:
    logger.info("GOOGLE_API_KEY found.")

# --- Singleton Instances (create once, reuse) ---
_llm_instance = None
_embeddings_instance = None
_cross_encoder_instance = None

# --- Qdrant Configuration ---
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY", None)
EMBEDDING_BATCH_SIZE = 10
EMBEDDING_BATCH_DELAY = 1.0


def get_llm() -> Any:
    global _llm_instance
    if _llm_instance is None:
        _llm_instance = llm_config.get_llm_client()
    return _llm_instance


def get_embeddings() -> Any:
    global _embeddings_instance
    if _embeddings_instance is None:
        _embeddings_instance = llm_config.get_embedding_client()
    return _embeddings_instance


def get_cross_encoder() -> Any:
    """Get the CrossEncoder instance (singleton pattern)."""
    global _cross_encoder_instance

    if not settings.ENABLE_RERANKER or settings.DEFAULT_LLM_PROVIDER == "fake":
        return None
    if _cross_encoder_instance is not None:
        return _cross_encoder_instance

    logger.info("[INIT] Initializing CrossEncoder (ms-marco-MiniLM-L-6-v2)...")
    try:
        # This will download the model on first run (~80MB)
        _cross_encoder_instance = HuggingFaceCrossEncoder(
            model_name=settings.RERANKER_MODEL
        )
        return _cross_encoder_instance
    except Exception as e:
        logger.error(f"[FAILED] Failed to initialize CrossEncoder: {e}")
        return None


_qdrant_client_instance = None


def get_qdrant_client():
    """Get Qdrant Client (singleton pattern)."""
    global _qdrant_client_instance
    if _qdrant_client_instance is None:
        _qdrant_client_instance = QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)
    return _qdrant_client_instance


def _check_embedding_contract(info, dimension=None):
    metadata = info.config.metadata or {}
    size = info.config.params.vectors.size
    if (
        metadata.get("embedding_model") != llm_config.embedding_id()
        or metadata.get("embedding_dimension") != size
        or (dimension is not None and size != dimension)
    ):
        raise ValueError(
            "Embedding model or dimension differs from the stored index. Please re-index the repository."
        )


def _write_sparse_index(texts, collection_name):
    target = os.path.join(settings.DATA_DIR, f"bm25_{collection_name}.json")
    documents = [
        {"page_content": doc.page_content, "metadata": doc.metadata} for doc in texts
    ]
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=settings.DATA_DIR, delete=False
        ) as f:
            tmp_path = f.name
            json.dump(documents, f, ensure_ascii=False, default=str)
        os.replace(tmp_path, target)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def create_vector_db(texts: List[Document], collection_name: str) -> int:
    """Return the number of documents indexed by the dense retriever."""
    if not texts:
        return 0
    embeddings = get_embeddings()
    if not embeddings:
        _write_sparse_index(texts, collection_name)
        return 0

    client = get_qdrant_client()
    dimension = len(embeddings.embed_query("dimension test"))
    if not dimension:
        raise ValueError("Embedding provider returned an empty vector.")
    if client.collection_exists(collection_name):
        _check_embedding_contract(client.get_collection(collection_name), dimension)
    else:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=dimension, distance=models.Distance.COSINE
            ),
            metadata={
                "embedding_model": llm_config.embedding_id(),
                "embedding_dimension": dimension,
            },
        )

    # Batch processing
    total_batches = (len(texts) + EMBEDDING_BATCH_SIZE - 1) // EMBEDDING_BATCH_SIZE

    for i in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[i : i + EMBEDDING_BATCH_SIZE]
        batch_num = (i // EMBEDDING_BATCH_SIZE) + 1

        logger.info(f"  Batch {batch_num}/{total_batches} ({len(batch)} chunks)")

        max_retries = 3
        for attempt in range(max_retries):
            try:
                vector_store = QdrantVectorStore(
                    client=client,
                    collection_name=collection_name,
                    embedding=embeddings,
                )
                ids = [
                    str(uuid5(NAMESPACE_URL, f"coderag/{collection_name}/{i + offset}"))
                    for offset in range(len(batch))
                ]
                vector_store.add_documents(batch, ids=ids)
                break
            except Exception as e:
                err_str = str(e).lower()
                if (
                    "quota" in err_str
                    or "rate" in err_str
                    or "resource_exhausted" in err_str
                ):
                    if attempt + 1 == max_retries:
                        raise
                    wait_time = (attempt + 1) * 30
                    logger.warning(
                        f"  [RATE_LIMIT] Rate limit hit, waiting {wait_time}s (retry {attempt + 1}/{max_retries})"
                    )
                    time.sleep(wait_time)
                else:
                    logger.error(f"Embedding batch failed: {e}", exc_info=True)
                    raise e

        # Delay between batches
        if i + EMBEDDING_BATCH_SIZE < len(texts):
            time.sleep(EMBEDDING_BATCH_DELAY)

    _write_sparse_index(texts, collection_name)
    logger.info(f"[OK] Successfully indexed chunks to {collection_name}")
    return len(texts)


# --- QA Chain Cache ---
# Global Cache for QA Chains (LRU + TTL)
# 10 chains max, 1 hour expiration
_qa_chain_cache = TTLCache(maxsize=10, ttl=3600)


def get_cached_qa_chain(collection_name: str) -> Optional[ConversationalRetrievalChain]:
    """
    Get QA chain with caching for performance.

    IMPORTANT: The returned chain has a **fresh** ConversationBufferWindowMemory
    that is safe to use from a single request.  The expensive retriever
    pipeline (Qdrant + BM25 + cross-encoder) is cached; memory is not.
    """
    if not collection_name:
        return None

    # Unique cache key per collection AND retrieval strategy
    cache_key = f"{collection_name}_hybrid"

    # Check cache
    if cache_key in _qa_chain_cache:
        logger.debug(f"[CACHE_HIT] QA chain cache hit for {collection_name}")
        cached_chain = _qa_chain_cache[cache_key]
        # Return a copy with fresh memory so concurrent requests don't share state
        return _clone_chain_with_fresh_memory(cached_chain)

    logger.debug(f"[CACHE_MISS] QA chain cache miss for {collection_name}")

    # Build new chain
    chain = get_qa_chain(collection_name)
    if chain:
        _qa_chain_cache[cache_key] = chain
        # Return a copy with fresh memory for the caller
        return _clone_chain_with_fresh_memory(chain)

    return chain


def _clone_chain_with_fresh_memory(
    chain: ConversationalRetrievalChain,
) -> ConversationalRetrievalChain:
    """Clone a chain and replace its memory with a fresh instance.

    This ensures that each request gets its own mutable memory buffer
    instead of sharing the one embedded in the cached chain.
    """
    fresh_memory = ConversationBufferWindowMemory(
        k=10, memory_key="chat_history", return_messages=True, output_key="answer"
    )
    # Pydantic v1 copy() drops fields excluded from serialization, including
    # callbacks used by ainvoke. Reuse the validated runtime components while
    # constructing a separate field dictionary and memory for this request.
    return type(chain).construct(**{**vars(chain), "memory": fresh_memory})


def clear_qa_chain_cache(collection_name: Optional[str] = None) -> None:
    """Clear QA chain cache."""
    global _qa_chain_cache
    if collection_name:
        key = f"{collection_name}_hybrid"
        if key in _qa_chain_cache:
            del _qa_chain_cache[key]
            logger.info(f"Cleared cache for repo: {collection_name}")
    else:
        _qa_chain_cache.clear()
        logger.info("[CACHE_CLEARED] QA chain cache cleared")


def get_qa_chain(collection_name: str) -> Optional[ConversationalRetrievalChain]:
    """
    Creates a Hybrid QA chain (Dense + Sparse + Rerank).
    """
    logger.info(
        f"[BUILDING] Building Hybrid QA chain for collection: {collection_name}..."
    )

    # 1. Setup Dense Retriever (Qdrant)
    embeddings = get_embeddings()
    if not embeddings:
        return None

    client = get_qdrant_client()
    if not client.collection_exists(collection_name):
        logger.error(f"[ERROR] Collection {collection_name} does not exist in Qdrant")
        return None

    _check_embedding_contract(client.get_collection(collection_name))
    vectorstore = QdrantVectorStore(
        client=client, collection_name=collection_name, embedding=embeddings
    )
    dense_retriever = vectorstore.as_retriever(
        search_type="similarity", search_kwargs={"k": 10}
    )  # Fetch more for reranking

    # 2. Setup Sparse Retriever (BM25)
    bm25_retriever = None
    bm25_path = os.path.join(settings.DATA_DIR, f"bm25_{collection_name}.json")
    if os.path.exists(bm25_path):
        try:
            with open(bm25_path, "r", encoding="utf-8") as f:
                bm25_data = json.load(f)
            # Reconstruct Documents and BM25Retriever from safe JSON data
            bm25_docs = [
                Document(page_content=d["page_content"], metadata=d.get("metadata", {}))
                for d in bm25_data
            ]
            bm25_retriever = BM25Retriever.from_documents(bm25_docs)
            bm25_retriever.k = 10  # Match dense k
            logger.info(f"[BM25] Loaded BM25 index from {bm25_path}")
        except Exception as e:
            logger.error(f"[BM25] Failed to load BM25 index: {e}")
    else:
        logger.warning(
            f"[BM25] No BM25 index found at {bm25_path}. Falling back to Dense only."
        )

    # 3. Combine into Ensemble (if BM25 exists)
    if bm25_retriever:
        logger.info("[HYBRID] Using Ensemble Retriever (Dense + Sparse)")
        # 0.5/0.5 weight is a good starting point
        base_retriever = EnsembleRetriever(
            retrievers=[dense_retriever, bm25_retriever], weights=[0.5, 0.5]
        )
    else:
        logger.info("[HYBRID] BM25 missing, using Dense Retriever only")
        base_retriever = dense_retriever

    # 4. Setup Reranker (Cross Encoder)
    cross_encoder = get_cross_encoder()
    if cross_encoder and isinstance(base_retriever, BaseRetriever):
        logger.info("[RERANK] Attaching CrossEncoder Reranker")
        compressor = CrossEncoderReranker(model=cross_encoder, top_n=5)
        # Wrap the base retriever with compression
        final_retriever = ContextualCompressionRetriever(
            base_compressor=compressor, base_retriever=base_retriever
        )
    else:
        logger.warning(
            "[RERANK] CrossEncoder unavailable or base retriever incompatible. Skipping rerank step."
        )
        final_retriever = base_retriever

    llm = get_llm()
    if not llm:
        return None

    # Define Prompts
    condense_template = """Given the following conversation and a follow up question, rephrase the follow up question to be a standalone question, in its original language.
    
    Chat History:
    {chat_history}
    Follow Up Input: {question}
    Standalone question:"""
    CONDENSE_QUESTION_PROMPT = PromptTemplate.from_template(condense_template)

    qa_template = """You are a Senior Principal Software Engineer.
    Use the following pieces of context (code snippets) to answer the question at the end.
    
    RULES:
    1. Be concise and technical. Avoid fluff.
    2. Cite the file name (source) for EVERY code block you reference. Format: [Source: file_path]
    3. If the answer is not in the context, say "I don't see that in the provided context."
    4. Format your answer in Markdown, using code blocks with language tags (e.g. ```python).

    Context:
    {context}

    Question: {question}

    Helpful Answer:"""
    QA_PROMPT = PromptTemplate.from_template(qa_template)

    # Build with a placeholder memory; get_cached_qa_chain will replace it
    # with a fresh instance for every request to prevent cross-request leakage.
    memory = ConversationBufferWindowMemory(
        k=10, memory_key="chat_history", return_messages=True, output_key="answer"
    )

    qs_chain = ConversationalRetrievalChain.from_llm(
        llm=llm,
        retriever=final_retriever,
        return_source_documents=True,
        memory=memory,
        condense_question_prompt=CONDENSE_QUESTION_PROMPT,
        combine_docs_chain_kwargs={"prompt": QA_PROMPT},
    )

    return qs_chain


# --- Resilience Helpers ---


class CircuitBreakerOpenError(RuntimeError):
    pass


class GenerationCircuit:
    """Short, per-worker cooldown after repeated transient provider failures."""

    def __init__(self):
        self.failures = 0
        self.open_until = 0.0

    def check(self):
        now = time.monotonic()
        if self.open_until > now:
            raise CircuitBreakerOpenError(
                "The model provider is temporarily unavailable."
            )
        if self.open_until:
            # Allow a single recovery probe. A cancelled probe times out too.
            self.open_until = now + 30

    def success(self):
        self.failures = 0
        self.open_until = 0.0

    def failure(self):
        self.failures += 1
        if self.failures >= 3:
            self.open_until = time.monotonic() + 30


_generation_circuit = GenerationCircuit()


def _transient(exc):
    code = (
        getattr(exc, "status_code", None)
        or getattr(getattr(exc, "response", None), "status_code", None)
        or getattr(exc, "code", None)
    )
    return isinstance(
        exc, (TimeoutError, ConnectionError, httpx.TransportError)
    ) or code in (408, 429, 500, 502, 503, 504)


async def _retry_generation(stream_factory):
    for attempt in range(3):
        _generation_circuit.check()
        delivered = False
        try:
            async with asyncio.timeout(60):
                async for event in stream_factory():
                    delivered = True
                    yield event
            _generation_circuit.success()
            return
        except Exception as exc:
            if not _transient(exc):
                raise
            _generation_circuit.failure()
            if delivered or attempt == 2:
                raise
            await asyncio.sleep(2**attempt)


async def invoke_chain_with_retry(chain, inputs: Dict[str, Any]):
    async def invoke():
        yield await chain.ainvoke(inputs)

    # Exhaust the iterator so the circuit records completion.
    async for result in _retry_generation(invoke):
        answer = result
    return answer


async def astream_chain_with_retry(chain, inputs: Dict[str, Any]):
    async for event in _retry_generation(lambda: chain.astream(inputs)):
        yield event
