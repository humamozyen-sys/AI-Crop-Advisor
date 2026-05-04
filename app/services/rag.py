"""
ChromaDB-backed RAG retriever using Ollama for dense embeddings.

Setup requirements:
  1. Install and start Ollama: https://ollama.com
  2. Pull the embedding model: ollama pull nomic-embed-text
  3. Set OLLAMA_BASE_URL and OLLAMA_EMBED_MODEL in .env (defaults shown below)

The collection is populated automatically from agronomy_kb.json on first run.
Subsequent starts skip population when the collection already has documents.
"""

import logging
import os
from pathlib import Path
from typing import Any

import chromadb
from chromadb.utils.embedding_functions import OllamaEmbeddingFunction

from app.services.data_store import load_kb

logger = logging.getLogger(__name__)

CHROMA_PERSIST_PATH = os.getenv("CHROMA_PERSIST_PATH", "./app/storage/chroma")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
_COLLECTION_NAME = "agronomy_kb"
# Cosine distance threshold: documents farther than this are dropped
_DISTANCE_CUTOFF = 0.85


def _entry_to_document(entry: dict[str, Any]) -> str:
    """Convert a KB entry dict into a rich text string for embedding."""
    treatments = " | ".join(
        f"{t['action']} ({t['type']}, {t['category']})"
        for t in entry.get("treatments", [])
    )
    return (
        f"Crop: {entry['crop']}. "
        f"Condition: {entry['condition'].replace('_', ' ')}. "
        f"Symptoms: {', '.join(entry.get('symptoms', []))}. "
        f"Climate risk zones: {', '.join(entry.get('risk_climate', []))}. "
        f"Treatments: {treatments}. "
        f"Prevention: {' '.join(entry.get('prevention', []))}. "
        f"Safety notes: {' '.join(entry.get('safety_notes', []))}."
    )


class ChromaRAGRetriever:
    """Semantic retriever backed by ChromaDB + Ollama embeddings."""

    def __init__(self) -> None:
        Path(CHROMA_PERSIST_PATH).mkdir(parents=True, exist_ok=True)

        self._embedding_fn = OllamaEmbeddingFunction(
            url=f"{OLLAMA_BASE_URL}/api/embeddings",
            model_name=OLLAMA_EMBED_MODEL,
        )
        self._client = chromadb.PersistentClient(path=CHROMA_PERSIST_PATH)
        self._collection = self._client.get_or_create_collection(
            name=_COLLECTION_NAME,
            embedding_function=self._embedding_fn,
            metadata={"hnsw:space": "cosine"},
        )

        # Cache KB for hydrating full entries from IDs returned by ChromaDB
        kb = load_kb()
        self._kb_by_id: dict[str, dict[str, Any]] = {e["id"]: e for e in kb}

        self._populate_if_empty(kb)

    def _populate_if_empty(self, kb: list[dict[str, Any]]) -> None:
        existing_count = self._collection.count()
        if existing_count >= len(kb):
            logger.info(
                "ChromaDB collection '%s' already has %d documents — skipping population.",
                _COLLECTION_NAME,
                existing_count,
            )
            return

        logger.info("Populating ChromaDB collection with %d KB entries…", len(kb))
        ids = [e["id"] for e in kb]
        documents = [_entry_to_document(e) for e in kb]
        metadatas = [
            {
                "crop": e["crop"],
                "condition": e["condition"],
                "climate_zones": ",".join(e.get("risk_climate", [])),
            }
            for e in kb
        ]

        # Upsert in a single batch (ChromaDB handles duplicates gracefully)
        self._collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
        logger.info("ChromaDB collection populated (%d entries).", len(kb))

    def query(
        self,
        crop: str,
        climate_zone: str,
        description: str,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """
        Return up to *top_k* KB entries most semantically similar to the query.
        The query text combines crop, climate zone, and the farmer's description
        so the embedding captures the full agronomic context.
        """
        query_text = (
            f"Crop: {crop}. "
            f"Climate zone: {climate_zone}. "
            f"Farmer report: {description}"
        )

        n = min(top_k, self._collection.count())
        if n == 0:
            logger.warning("ChromaDB collection is empty; returning no context.")
            return []

        results = self._collection.query(
            query_texts=[query_text],
            n_results=n,
            include=["metadatas", "distances"],
        )

        retrieved: list[dict[str, Any]] = []
        for doc_id, distance in zip(
            results["ids"][0], results["distances"][0]
        ):
            if distance > _DISTANCE_CUTOFF:
                continue  # too dissimilar
            entry = self._kb_by_id.get(doc_id)
            if entry:
                retrieved.append(entry)

        logger.debug(
            "RAG query returned %d/%d results (crop=%s, climate=%s).",
            len(retrieved),
            n,
            crop,
            climate_zone,
        )
        return retrieved

    def health_check(self) -> bool:
        """Verify Ollama is reachable by embedding a short probe string."""
        try:
            self._embedding_fn(["health check"])
            return True
        except Exception as exc:
            logger.error("Ollama embedding health check failed: %s", exc)
            return False
