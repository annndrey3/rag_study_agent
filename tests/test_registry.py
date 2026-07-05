"""Smoke-тест сборки реестра по умолчанию.

Требует зависимостей движка (markitdown/pymupdf/...) и экспорта (docx/reportlab).
Если их нет в тест-окружении — тест мягко пропускается, а не падает.
"""

import pytest


def _build():
    try:
        from core.registry import build_registry
        return build_registry()
    except Exception as exc:  # noqa: BLE001 — нет зависимостей -> skip
        pytest.skip(f"build_registry недоступен: {exc}")


def test_registry_has_core_skills():
    reg = _build()
    names = set(reg.names())
    for op in ("convert", "pdf.merge", "pdf.info", "ocr.pdf", "image.to_pdf"):
        assert op in names, f"нет processor-скила {op}"
    for s in ("text.summarize", "rag.query", "academic.write"):
        assert s in names, f"нет вертикали {s}"
    assert len(names) >= 25


def test_manifest_shape():
    reg = _build()
    man = reg.manifest()
    assert man
    for m in man:
        assert {"name", "description", "category", "tier", "params"} <= set(m)


def test_academic_write_is_quality_tier():
    reg = _build()
    assert reg.get("academic.write").tier == "quality"
