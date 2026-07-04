"""
RagService — конвейер ретрив-augmented generation.

Ингестия: файл -> Markdown (MarkItDown, наш processor) -> чанки -> эмбеддинги
(LLM-шлюз, тир "embed") -> Qdrant.
Запрос: эмбеддинг вопроса -> поиск ближайших чанков -> (опц.) ответ LLM с
опорой только на найденный контекст и указанием источников.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..llm import LLMGateway
from .chunk import chunk_text
from .store import VectorStore

_READABLE_MD = {".md", ".markdown", ".txt"}


def _import_processor():
    try:
        import processor  # type: ignore
        return processor
    except ImportError:
        candidate = Path(__file__).resolve().parents[2] / "agents" / "study"
        if candidate.exists():
            sys.path.insert(0, str(candidate))
        import processor  # type: ignore
        return processor


class RagService:
    def __init__(
        self,
        gateway: Optional[LLMGateway] = None,
        *,
        url: Optional[str] = None,
        path: Optional[str] = None,
        chunk_size: int = 800,
        overlap: int = 150,
        embed_tier: str = "embed",
    ) -> None:
        self.gateway = gateway or LLMGateway()
        self._url = url
        self._path = path
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.embed_tier = embed_tier
        self._stores: Dict[str, VectorStore] = {}

    # ------------------------------------------------------------------ #
    def store(self, collection: str) -> VectorStore:
        if collection not in self._stores:
            self._stores[collection] = VectorStore(
                collection, url=self._url, path=self._path
            )
        return self._stores[collection]

    def _to_markdown(self, path: str) -> str:
        p = Path(path)
        if p.suffix.lower() in _READABLE_MD:
            return p.read_text(encoding="utf-8", errors="ignore")
        return _import_processor().convert.to_markdown(str(p))

    # ------------------------------------------------------------------ #
    def ingest_file(
        self, path: str, collection: str = "default", workspace: str = "."
    ) -> Dict[str, Any]:
        abs_path = path if Path(path).is_absolute() else str(Path(workspace) / path)
        if not Path(abs_path).exists():
            raise FileNotFoundError(f"Файл не найден: {abs_path}")

        text = self._to_markdown(abs_path)
        chunks = chunk_text(text, self.chunk_size, self.overlap)
        if not chunks:
            return {"source": Path(abs_path).name, "chunks": 0, "collection": collection}

        vectors = self.gateway.embed(chunks, tier=self.embed_tier)
        payloads = [
            {"text": c, "source": Path(abs_path).name, "chunk": i}
            for i, c in enumerate(chunks)
        ]
        store = self.store(collection)
        n = store.upsert(vectors, payloads)
        return {
            "source": Path(abs_path).name,
            "chunks": n,
            "collection": collection,
            "store": store.mode,
            "total_in_collection": store.count(),
        }

    def ingest_folder(
        self, folder: str, collection: str = "default", workspace: str = "."
    ) -> Dict[str, Any]:
        base = Path(folder) if Path(folder).is_absolute() else Path(workspace) / folder
        results = []
        for p in sorted(base.iterdir()):
            if p.is_file():
                try:
                    results.append(self.ingest_file(str(p), collection))
                except Exception as exc:  # noqa: BLE001
                    results.append({"source": p.name, "error": str(exc)})
        return {"collection": collection, "files": results}

    # ------------------------------------------------------------------ #
    def search(
        self, query: str, collection: str = "default", top_k: int = 5
    ) -> List[Dict[str, Any]]:
        vector = self.gateway.embed([query], tier=self.embed_tier)[0]
        return self.store(collection).search(vector, top_k=top_k)

    def answer(
        self,
        query: str,
        collection: str = "default",
        top_k: int = 5,
        tier: str = "quality",
    ) -> Dict[str, Any]:
        hits = self.search(query, collection, top_k=top_k)
        if not hits:
            return {"answer": "В базе нет релевантных данных.", "sources": []}

        context = "\n\n---\n\n".join(
            f"[{h['source']}#{h['chunk']}] {h['text']}" for h in hits
        )
        prompt = (
            f"Вопрос: {query}\n\n"
            f"Контекст (используй ТОЛЬКО его, не выдумывай):\n{context}\n\n"
            "Ответь на языке вопроса, кратко и точно, ссылаясь на источники в "
            "квадратных скобках. Если контекста недостаточно — так и скажи."
        )
        ans = self.gateway.chat(
            prompt,
            system="Ты ассистент, отвечающий строго по предоставленному контексту.",
            tier=tier,
        )
        return {
            "answer": ans,
            "sources": [
                {"source": h["source"], "chunk": h["chunk"], "score": round(h["score"], 4)}
                for h in hits
            ],
        }
