"""
academic — вертикаль академических работ (курсовые/дипломные/самостоятельные).

Конвейер AcademicWriter: источники -> RAG -> план -> разделы (grounded) ->
сборка -> экспорт (Markdown/DOCX/PDF).
"""

from .writer import AcademicWriter
from . import export

__all__ = ["AcademicWriter", "export"]
