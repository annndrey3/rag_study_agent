"""
OCR (распознавание текста) на OCRmyPDF и Tesseract.

Требуют системные бинарники (устанавливаются в Docker-образе):
  * tesseract-ocr (+ языковые пакеты)
  * ghostscript   (нужен OCRmyPDF)
"""

from __future__ import annotations

from pathlib import Path
from typing import List


def ocr_pdf(
    input: str,
    output: str,
    language: str = "eng+rus",
    force: bool = False,
) -> List[str]:
    """
    Добавить в PDF текстовый (поисковый) слой поверх сканов.

    :param language: коды языков Tesseract через '+', напр. "eng+rus".
    :param force: перераспознать даже страницы, где текст уже есть.
    """
    try:
        import ocrmypdf
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Для ocr_pdf нужен пакет 'ocrmypdf' и бинарники tesseract/ghostscript"
        ) from exc

    ocrmypdf.ocr(
        input,
        output,
        language=language,
        force_ocr=force,
        skip_text=not force,
        progress_bar=False,
    )
    return [output]


def ocr_image(input: str, output: str, language: str = "eng+rus") -> List[str]:
    """Распознать текст на изображении и сохранить в .txt."""
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Для ocr_image нужны пакеты 'pytesseract' + 'Pillow' и бинарник tesseract"
        ) from exc

    with Image.open(input) as im:
        text = pytesseract.image_to_string(im, lang=language)

    out = output if output.endswith(".txt") else output + ".txt"
    Path(out).write_text(text, encoding="utf-8")
    return [out]
