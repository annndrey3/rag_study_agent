"""
Векторное хранилище поверх Qdrant.

Три режима подключения (по убыванию приоритета), выбираются автоматически:
  * сервер   — если задан QDRANT_URL (напр. http://qdrant:5185);
  * локально — если задан QDRANT_PATH (встроенный Qdrant, файловое хранилище);
  * в памяти — иначе (удобно для тестов/разработки).

Размерность вектора определяется динамически при создании коллекции, поэтому
хранилище не зависит от конкретной модели эмбеддингов.
"""

from __future__ import annotations

import os
import uuid
from typing import Any, Dict, List, Optional, Sequence


class VectorStore:
    def __init__(
        self,
        collection: str,
        *,
        url: Optional[str] = None,
        path: Optional[str] = None,
    ) -> None:
        try:
            from qdrant_client import QdrantClient
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "Для RAG нужен пакет 'qdrant-client' (pip install qdrant-client)"
            ) from exc

        self.collection = collection
        url = url or os.getenv("QDRANT_URL")
        path = path or os.getenv("QDRANT_PATH")

        if url:
            self._client = QdrantClient(url=url)
            self.mode = f"server:{url}"
        elif path:
            self._client = QdrantClient(path=path)
            self.mode = f"local:{path}"
        else:
            self._client = QdrantClient(location=":memory:")
            self.mode = "memory"

    # ------------------------------------------------------------------ #
    def ensure_collection(self, dim: int) -> None:
        from qdrant_client.models import Distance, VectorParams

        if self._client.collection_exists(self.collection):
            return
        self._client.create_collection(
            collection_name=self.collection,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
        )

    def upsert(
        self,
        vectors: Sequence[Sequence[float]],
        payloads: Sequence[Dict[str, Any]],
    ) -> int:
        from qdrant_client.models import PointStruct

        if not vectors:
            return 0
        self.ensure_collection(len(vectors[0]))
        points = [
            PointStruct(id=str(uuid.uuid4()), vector=list(vec), payload=dict(pl))
            for vec, pl in zip(vectors, payloads)
        ]
        self._client.upsert(collection_name=self.collection, points=points)
        return len(points)

    def search(
        self, vector: Sequence[float], top_k: int = 5
    ) -> List[Dict[str, Any]]:
        if not self._client.collection_exists(self.collection):
            return []
        hits = self._client.query_points(
            collection_name=self.collection,
            query=list(vector),
            limit=top_k,
            with_payload=True,
        ).points
        return [
            {"score": h.score, **(h.payload or {})}
            for h in hits
        ]

    def count(self) -> int:
        if not self._client.collection_exists(self.collection):
            return 0
        return self._client.count(self.collection).count

    def list_sources(self) -> List[str]:
        """Уникальные имена источников в коллекции (для списка литературы)."""
        if not self._client.collection_exists(self.collection):
            return []
        sources: List[str] = []
        seen = set()
        offset = None
        while True:
            points, offset = self._client.scroll(
                collection_name=self.collection,
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for p in points:
                src = (p.payload or {}).get("source")
                if src and src not in seen:
                    seen.add(src)
                    sources.append(src)
            if offset is None:
                break
        return sorted(sources)

    def first_text(self, source: str) -> str:
        """Текст первого фрагмента заданного источника (для цитаты/аннотации)."""
        if not self._client.collection_exists(self.collection):
            return ""
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        points, _ = self._client.scroll(
            collection_name=self.collection,
            scroll_filter=Filter(
                must=[FieldCondition(key="source", match=MatchValue(value=source))]
            ),
            limit=1,
            with_payload=True,
            with_vectors=False,
        )
        return (points[0].payload or {}).get("text", "") if points else ""

    def reset(self) -> None:
        if self._client.collection_exists(self.collection):
            self._client.delete_collection(self.collection)
