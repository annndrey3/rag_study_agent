"""
Разбиение текста на перекрывающиеся фрагменты для эмбеддинга.

Стратегия: режем по абзацам, копим до ~chunk_size символов, между соседними
фрагментами оставляем overlap символов (чтобы не терять контекст на границах).
Слишком большие абзацы дробятся по предложениям.
"""

from __future__ import annotations

import re
from typing import List

_PARA = re.compile(r"\n\s*\n")
_SENT = re.compile(r"(?<=[.!?。！？])\s+")


def _split_paragraph(paragraph: str, chunk_size: int) -> List[str]:
    """Разбить длинный абзац по предложениям до размера chunk_size."""
    if len(paragraph) <= chunk_size:
        return [paragraph]
    parts: List[str] = []
    buf = ""
    for sent in _SENT.split(paragraph):
        if buf and len(buf) + len(sent) + 1 > chunk_size:
            parts.append(buf.strip())
            buf = sent
        else:
            buf = f"{buf} {sent}".strip()
    if buf.strip():
        parts.append(buf.strip())
    return parts


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 150) -> List[str]:
    """Вернуть список фрагментов текста с перекрытием."""
    text = (text or "").strip()
    if not text:
        return []

    # Собираем «атомы» — абзацы, крупные дробим по предложениям.
    atoms: List[str] = []
    for para in _PARA.split(text):
        para = para.strip()
        if para:
            atoms.extend(_split_paragraph(para, chunk_size))

    chunks: List[str] = []
    buf = ""
    for atom in atoms:
        if buf and len(buf) + len(atom) + 2 > chunk_size:
            chunks.append(buf.strip())
            # перекрытие: хвост предыдущего фрагмента в начало следующего
            tail = buf[-overlap:] if overlap > 0 else ""
            buf = f"{tail} {atom}".strip()
        else:
            buf = f"{buf}\n\n{atom}".strip()
    if buf.strip():
        chunks.append(buf.strip())
    return chunks
