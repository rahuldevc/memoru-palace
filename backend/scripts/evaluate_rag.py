"""Run retrieval-only checks or the full free-stack RAGAS evaluation.

Examples:
    python scripts/evaluate_rag.py --retrieval-only
    python scripts/evaluate_rag.py --limit 5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPOSITORY_DIR / ".env")

from services.chunker import chunk_documents  # noqa: E402
from services.embedder import MODEL_NAME, get_embedder  # noqa: E402
from services.evaluation import (  # noqa: E402
    collect_ragas_rows,
    load_eval_dataset,
    retrieval_hit_rate,
)
from services.llm import GeminiService  # noqa: E402
from services.logging_config import configure_logging  # noqa: E402
from services.parser import parse_document  # noqa: E402
from services.retriever import HybridRetriever  # noqa: E402
from services.vector_store import get_vector_store  # noqa: E402

configure_logging()
logger = logging.getLogger("evaluation")


def build_eval_index(vault_id: str, source_dir: Path) -> HybridRetriever:
    # Each file gets its own document id so evaluation mirrors real ingestion,
    # where chunks are deletable and traceable per source rather than in bulk.
    chunks: list[dict] = []
    sources = [
        source_path
        for source_path in sorted(source_dir.glob("*"))
        if source_path.suffix.lower() in {".md", ".txt", ".pdf", ".docx"}
    ]
    for index, source_path in enumerate(sources, start=1):
        chunks.extend(
            chunk_documents(parse_document(source_path), vault_id=vault_id, document_id=index)
        )
    if not chunks:
        raise RuntimeError("No evaluation chunks were produced")

    embedder = get_embedder()
    store = get_vector_store()
    store.upsert(vault_id, embedder.embed_chunks(chunks))
    return HybridRetriever(embedder=embedder, vector_store=store)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Memory Palace RAG quality")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=REPOSITORY_DIR / "tests" / "eval_dataset.json",
    )
    parser.add_argument(
        "--sources",
        type=Path,
        default=REPOSITORY_DIR / "tests" / "fixtures" / "eval_sources",
    )
    parser.add_argument("--vault-id", default="ragas_eval")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument(
        "--output",
        type=Path,
        default=REPOSITORY_DIR / "tests" / "ragas_results.json",
    )
    args = parser.parse_args()
    logger.info(
        "evaluation_started dataset=%s retrieval_only=%s limit=%s",
        args.dataset,
        args.retrieval_only,
        args.limit,
    )

    items = load_eval_dataset(args.dataset)
    if args.limit:
        items = items[: args.limit]
    retriever = build_eval_index(args.vault_id, args.sources)

    if args.retrieval_only:
        hit_rate = retrieval_hit_rate(items, vault_id=args.vault_id, retriever=retriever)
        summary = {"items": len(items), "retrieval_hit_rate": hit_rate}
        logger.info("evaluation_retrieval_complete summary=%s", json.dumps(summary))
        print(json.dumps(summary, indent=2))
        return

    if not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("GEMINI_API_KEY is required for full RAGAS evaluation")
    model_name = os.getenv("GEMINI_MODEL", "").strip()
    if not model_name:
        raise SystemExit("GEMINI_MODEL is required for full RAGAS evaluation")

    # Import before generating answers so a missing package costs no provider quota.
    try:
        from datasets import Dataset
        from langchain_community.embeddings import HuggingFaceEmbeddings
        from langchain_google_genai import ChatGoogleGenerativeAI
        from ragas import evaluate
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.llms import LangchainLLMWrapper
        from ragas.metrics import answer_relevancy, context_precision, faithfulness
    except ImportError as exc:
        raise SystemExit(
            f"Full RAGAS evaluation needs extra packages ({exc}). "
            "Run: pip install -r backend/requirements-eval.txt"
        ) from exc

    llm = GeminiService(provider="gemini", model_name=model_name)
    data, hit_rate = await collect_ragas_rows(
        items,
        vault_id=args.vault_id,
        retriever=retriever,
        llm=llm,
    )

    ragas_llm = LangchainLLMWrapper(
        ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=os.environ["GEMINI_API_KEY"],
            temperature=0,
        )
    )
    ragas_embeddings = LangchainEmbeddingsWrapper(
        HuggingFaceEmbeddings(model_name=MODEL_NAME)
    )
    results = evaluate(
        Dataset.from_dict(data),
        metrics=[faithfulness, answer_relevancy, context_precision],
        llm=ragas_llm,
        embeddings=ragas_embeddings,
        raise_exceptions=False,
    )
    frame = results.to_pandas()
    metric_names = ["faithfulness", "answer_relevancy", "context_precision"]
    summary = {
        "items": len(items),
        "retrieval_hit_rate": hit_rate,
        "metrics": {name: float(frame[name].mean()) for name in metric_names},
    }
    args.output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    logger.info("evaluation_complete output=%s summary=%s", args.output, json.dumps(summary))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
