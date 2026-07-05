"""Smoke-тесты чанкинга текста для RAG (чистые)."""

from core.rag.chunk import chunk_text


def test_empty_returns_empty():
    assert chunk_text("") == []
    assert chunk_text("   \n\n  ") == []


def test_short_text_single_chunk():
    assert chunk_text("Один короткий абзац.", chunk_size=800, overlap=100) == [
        "Один короткий абзац."
    ]


def test_splits_into_multiple_nonempty_chunks():
    text = "\n\n".join(
        f"Абзац {i}: трохи наукового тексту для достатнього обсягу." for i in range(60)
    )
    chunks = chunk_text(text, chunk_size=200, overlap=50)
    assert len(chunks) > 1
    assert all(c.strip() for c in chunks)


def test_long_paragraph_split_by_sentences():
    para = " ".join(f"Речення номер {i}." for i in range(200))
    chunks = chunk_text(para, chunk_size=150, overlap=30)
    assert len(chunks) > 1
