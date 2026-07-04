"""
Многофункциональный обработчик файлов.

Единый движок поверх топовых open-source библиотек:
  * MarkItDown (Microsoft)  — любой документ -> Markdown/текст
  * PyMuPDF (fitz)          — операции с PDF (merge/split/rotate/extract/...)
  * pikepdf (qpdf)          — шифрование, ремонт, линеаризация PDF
  * Pillow + img2pdf        — изображения <-> PDF, конвертация, ресайз
  * OCRmyPDF / Tesseract    — распознавание текста в сканах

Точка входа — :func:`dispatch`, которая принимает :class:`JobSpec`
и вызывает нужную операцию. Используется как из study-agent (воркер),
так и напрямую из CLI/тестов.
"""

from .jobs import JobSpec, JobResult, dispatch, OPERATIONS

__all__ = ["JobSpec", "JobResult", "dispatch", "OPERATIONS"]
