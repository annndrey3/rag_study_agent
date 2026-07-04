"""
Операции с PDF на PyMuPDF (fitz) и pikepdf (qpdf).

Все функции принимают/возвращают пути к файлам и возвращают список
созданных выходных файлов (для единообразного отчёта воркера).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple


def _fitz():
    import fitz  # PyMuPDF

    return fitz


def _ensure_dir(path: str) -> None:
    Path(path).mkdir(parents=True, exist_ok=True)


def _parse_pages(spec: str, page_count: int) -> List[int]:
    """
    Разобрать спецификацию страниц вида "1,3,5-8" в список 0-based индексов.
    Пустая строка / None -> все страницы.
    """
    if not spec:
        return list(range(page_count))
    result: List[int] = []
    for chunk in str(spec).split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            a, b = chunk.split("-", 1)
            start = int(a) - 1
            end = int(b) - 1
            result.extend(range(start, end + 1))
        else:
            result.append(int(chunk) - 1)
    # валидация диапазона
    return [p for p in result if 0 <= p < page_count]


# --------------------------------------------------------------------------- #
# Объединение / разбиение
# --------------------------------------------------------------------------- #
def merge(inputs: Sequence[str], output: str) -> List[str]:
    """Склеить несколько PDF в один."""
    fitz = _fitz()
    if not inputs:
        raise ValueError("merge: не переданы входные файлы")
    out = fitz.open()
    try:
        for src_path in inputs:
            with fitz.open(src_path) as src:
                out.insert_pdf(src)
        out.save(output, garbage=4, deflate=True)
    finally:
        out.close()
    return [output]


def split(
    input: str,
    output_dir: str,
    ranges: Optional[Sequence[str]] = None,
) -> List[str]:
    """
    Разбить PDF.

    * ranges=None            -> один файл на каждую страницу.
    * ranges=["1-3","4-8"]   -> по одному файлу на каждый диапазон.
    """
    fitz = _fitz()
    _ensure_dir(output_dir)
    stem = Path(input).stem
    produced: List[str] = []

    with fitz.open(input) as src:
        n = src.page_count
        if ranges:
            for idx, rng in enumerate(ranges, start=1):
                pages = _parse_pages(rng, n)
                if not pages:
                    continue
                dst = fitz.open()
                for p in pages:
                    dst.insert_pdf(src, from_page=p, to_page=p)
                out_path = os.path.join(output_dir, f"{stem}_part{idx}.pdf")
                dst.save(out_path)
                dst.close()
                produced.append(out_path)
        else:
            for p in range(n):
                dst = fitz.open()
                dst.insert_pdf(src, from_page=p, to_page=p)
                out_path = os.path.join(output_dir, f"{stem}_page{p + 1}.pdf")
                dst.save(out_path)
                dst.close()
                produced.append(out_path)
    return produced


def delete_pages(input: str, output: str, pages: str) -> List[str]:
    """Удалить указанные страницы ("1,3,5-8") и сохранить остальное."""
    fitz = _fitz()
    with fitz.open(input) as doc:
        to_delete = sorted(set(_parse_pages(pages, doc.page_count)), reverse=True)
        for p in to_delete:
            doc.delete_page(p)
        doc.save(output, garbage=4, deflate=True)
    return [output]


def rotate(input: str, output: str, degrees: int = 90, pages: str = "") -> List[str]:
    """Повернуть страницы на кратный 90° угол."""
    fitz = _fitz()
    with fitz.open(input) as doc:
        targets = _parse_pages(pages, doc.page_count)
        for p in targets:
            page = doc[p]
            page.set_rotation((page.rotation + degrees) % 360)
        doc.save(output, garbage=4, deflate=True)
    return [output]


# --------------------------------------------------------------------------- #
# Извлечение
# --------------------------------------------------------------------------- #
def extract_text(input: str, output: str) -> List[str]:
    """Извлечь чистый текст всех страниц."""
    fitz = _fitz()
    with fitz.open(input) as doc:
        text = "\n\n".join(page.get_text() for page in doc)
    with open(output, "w", encoding="utf-8") as fh:
        fh.write(text)
    return [output]


def extract_images(input: str, output_dir: str) -> List[str]:
    """Извлечь встроенные растровые изображения."""
    fitz = _fitz()
    _ensure_dir(output_dir)
    stem = Path(input).stem
    produced: List[str] = []
    with fitz.open(input) as doc:
        seen = set()
        for page_index in range(doc.page_count):
            for img in doc.get_page_images(page_index):
                xref = img[0]
                if xref in seen:
                    continue
                seen.add(xref)
                info = doc.extract_image(xref)
                ext = info.get("ext", "png")
                out_path = os.path.join(
                    output_dir, f"{stem}_img{xref}.{ext}"
                )
                with open(out_path, "wb") as fh:
                    fh.write(info["image"])
                produced.append(out_path)
    return produced


def pdf_to_images(input: str, output_dir: str, dpi: int = 150) -> List[str]:
    """Отрендерить каждую страницу PDF в PNG."""
    fitz = _fitz()
    _ensure_dir(output_dir)
    stem = Path(input).stem
    produced: List[str] = []
    with fitz.open(input) as doc:
        for p in range(doc.page_count):
            pix = doc[p].get_pixmap(dpi=dpi)
            out_path = os.path.join(output_dir, f"{stem}_page{p + 1}.png")
            pix.save(out_path)
            produced.append(out_path)
    return produced


# --------------------------------------------------------------------------- #
# Сжатие / водяной знак
# --------------------------------------------------------------------------- #
def compress(input: str, output: str) -> List[str]:
    """Сжать PDF (удаление мусора, дефляция потоков)."""
    fitz = _fitz()
    with fitz.open(input) as doc:
        doc.save(output, garbage=4, deflate=True, clean=True, deflate_images=True)
    return [output]


def watermark(
    input: str,
    output: str,
    text: str = "CONFIDENTIAL",
    opacity: float = 0.15,
    fontsize: int = 48,
) -> List[str]:
    """Наложить диагональный (45°) текстовый водяной знак на все страницы."""
    fitz = _fitz()
    with fitz.open(input) as doc:
        for page in doc:
            rect = page.rect
            pivot = fitz.Point(rect.width * 0.5, rect.height * 0.5)
            # Поворот на произвольный угол задаётся матрицей morph, а не rotate
            # (insert_text/TextWriter принимают в rotate только кратные 90°).
            matrix = fitz.Matrix(1, 1).prerotate(45)
            writer = fitz.TextWriter(rect, opacity=opacity, color=(0.5, 0.5, 0.5))
            start = fitz.Point(rect.width * 0.18, rect.height * 0.5)
            writer.append(start, text, fontsize=fontsize)
            writer.write_text(page, morph=(pivot, matrix))
        doc.save(output, garbage=4, deflate=True)
    return [output]


# --------------------------------------------------------------------------- #
# Шифрование (pikepdf / qpdf)
# --------------------------------------------------------------------------- #
def encrypt(input: str, output: str, password: str, owner: Optional[str] = None) -> List[str]:
    """Зашифровать PDF (AES-256, R=6)."""
    import pikepdf

    with pikepdf.open(input) as pdf:
        pdf.save(
            output,
            encryption=pikepdf.Encryption(
                user=password, owner=owner or password, R=6
            ),
        )
    return [output]


def decrypt(input: str, output: str, password: str) -> List[str]:
    """Снять пароль/шифрование с PDF."""
    import pikepdf

    with pikepdf.open(input, password=password) as pdf:
        pdf.save(output)
    return [output]


def repair(input: str, output: str) -> List[str]:
    """Починить/линеаризовать повреждённый PDF через qpdf."""
    import pikepdf

    with pikepdf.open(input) as pdf:
        pdf.save(output, linearize=True)
    return [output]


# --------------------------------------------------------------------------- #
# Информация
# --------------------------------------------------------------------------- #
def info(input: str) -> dict:
    """Метаданные и базовая статистика PDF."""
    fitz = _fitz()
    with fitz.open(input) as doc:
        return {
            "pages": doc.page_count,
            "metadata": dict(doc.metadata or {}),
            "encrypted": doc.is_encrypted,
            "size_bytes": os.path.getsize(input),
        }
