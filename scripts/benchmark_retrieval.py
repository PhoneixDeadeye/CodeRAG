import os
import sys
import time
import json
import statistics
from pathlib import Path

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_community.retrievers import BM25Retriever
from app.services.ingest import _process_repo_files

BENCHMARK_QUERIES = [
    {
        "query": "How is JWT token created, decoded and refreshed?",
        "expected_targets": ["auth.py"],
    },
    {
        "query": "How is database session managed with async SQLite and SQLAlchemy?",
        "expected_targets": ["database.py"],
    },
    {
        "query": "Where is secret redaction implemented for AWS keys and tokens?",
        "expected_targets": ["ingest.py"],
    },
    {
        "query": "How is hybrid retrieval combining BM25 and vector search configured?",
        "expected_targets": ["rag_engine.py"],
    },
    {
        "query": "How are Prometheus metrics and request durations tracked?",
        "expected_targets": ["metrics.py"],
    },
    {
        "query": "How is SSRF protection enforced on git repository URLs?",
        "expected_targets": ["security.py", "utils.py"],
    },
    {
        "query": "What endpoints handle chat streaming with Server-Sent Events (SSE)?",
        "expected_targets": ["streaming.py"],
    },
    {
        "query": "How are API rate limits checked using sliding window or fixed window?",
        "expected_targets": ["rate_limiter.py"],
    },
    {
        "query": "Where are global exception handlers and HTTP error models defined?",
        "expected_targets": ["errors.py"],
    },
    {
        "query": "How is repository diff comparison analyzed by LLM?",
        "expected_targets": ["diff.py"],
    },
    {
        "query": "How does RAG evaluation calculate faithfulness and answer relevance?",
        "expected_targets": ["rag_eval.py"],
    },
    {
        "query": "What settings and environment variables are loaded for the application?",
        "expected_targets": ["config.py"],
    },
]


def run_retrieval_benchmark():
    app_dir = Path(__file__).resolve().parent.parent / "app"
    print(f"Indexing code chunks from: {app_dir}")

    # Ingest documents
    docs = _process_repo_files(str(app_dir), repo_url="local://CodeRAG/app")
    print(f"Total chunks indexed: {len(docs)}")

    # Initialize BM25 retriever
    t0 = time.perf_counter()
    retriever = BM25Retriever.from_documents(docs)
    retriever.k = 10
    index_time_ms = (time.perf_counter() - t0) * 1000
    print(f"Retriever index built in {index_time_ms:.2f} ms")

    latencies = []
    reciprocal_ranks = []
    recall_at_1 = []
    recall_at_3 = []
    recall_at_5 = []
    recall_at_10 = []

    query_results = []

    print("\n--- Running Retrieval Evaluation Benchmark ---")
    for item in BENCHMARK_QUERIES:
        query = item["query"]
        expected = item["expected_targets"]

        # Benchmark retrieval latency
        t_start = time.perf_counter()
        retrieved_docs = retriever.invoke(query)
        latency_ms = (time.perf_counter() - t_start) * 1000
        latencies.append(latency_ms)

        # Find ranks of expected targets
        retrieved_files = [
            os.path.basename(
                doc.metadata.get("source", doc.metadata.get("filename", ""))
            )
            for doc in retrieved_docs
        ]

        first_match_rank = None
        for rank_idx, fname in enumerate(retrieved_files, start=1):
            if any(target in fname for target in expected):
                first_match_rank = rank_idx
                break

        rr = 1.0 / first_match_rank if first_match_rank is not None else 0.0
        reciprocal_ranks.append(rr)

        r1 = 1.0 if (first_match_rank is not None and first_match_rank <= 1) else 0.0
        r3 = 1.0 if (first_match_rank is not None and first_match_rank <= 3) else 0.0
        r5 = 1.0 if (first_match_rank is not None and first_match_rank <= 5) else 0.0
        r10 = 1.0 if (first_match_rank is not None and first_match_rank <= 10) else 0.0

        recall_at_1.append(r1)
        recall_at_3.append(r3)
        recall_at_5.append(r5)
        recall_at_10.append(r10)

        query_results.append(
            {
                "query": query,
                "expected": expected,
                "first_match_rank": first_match_rank,
                "reciprocal_rank": round(rr, 4),
                "latency_ms": round(latency_ms, 2),
                "top_3_retrieved": retrieved_files[:3],
            }
        )
        print(
            f"Query: '{query[:45]}...' -> Match Rank: {first_match_rank} | Latency: {latency_ms:.2f} ms"
        )

    # Metrics summary
    mrr = statistics.mean(reciprocal_ranks)
    mean_latency = statistics.mean(latencies)
    median_latency = statistics.median(latencies)
    p95_latency = (
        statistics.quantiles(latencies, n=20)[-1]
        if len(latencies) >= 20
        else max(latencies)
    )
    min_latency = min(latencies)
    max_latency = max(latencies)

    avg_r1 = statistics.mean(recall_at_1)
    avg_r3 = statistics.mean(recall_at_3)
    avg_r5 = statistics.mean(recall_at_5)
    avg_r10 = statistics.mean(recall_at_10)

    summary = {
        "dataset_chunks": len(docs),
        "total_test_queries": len(BENCHMARK_QUERIES),
        "retrieval_metrics": {
            "Recall@1": round(avg_r1, 4),
            "Recall@3": round(avg_r3, 4),
            "Recall@5": round(avg_r5, 4),
            "Recall@10": round(avg_r10, 4),
            "MRR": round(mrr, 4),
        },
        "latency_metrics_ms": {
            "mean": round(mean_latency, 2),
            "median_p50": round(median_latency, 2),
            "p95": round(p95_latency, 2),
            "min": round(min_latency, 2),
            "max": round(max_latency, 2),
        },
        "query_details": query_results,
    }

    out_path = (
        Path(__file__).resolve().parent.parent / "retrieval_benchmark_results.json"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\n[DONE] Benchmark results saved to {out_path}")
    print(json.dumps(summary["retrieval_metrics"], indent=2))
    print(json.dumps(summary["latency_metrics_ms"], indent=2))
    return summary


if __name__ == "__main__":
    run_retrieval_benchmark()
