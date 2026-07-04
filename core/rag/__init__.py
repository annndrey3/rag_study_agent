"""
RAG-подсистема: ингестия документов в векторную базу и поиск/ответы.

  * chunk   — разбиение текста на перекрывающиеся фрагменты.
  * store   — векторное хранилище поверх Qdrant (сервер / локально / в памяти).
  * service — конвейер: файл -> Markdown (MarkItDown) -> чанки -> эмбеддинги
              (LLM-шлюз, тир "embed") -> Qdrant; плюс поиск и RAG-ответ.
"""

from .chunk import chunk_text
from .store import VectorStore
from .service import RagService

__all__ = ["chunk_text", "VectorStore", "RagService"]
