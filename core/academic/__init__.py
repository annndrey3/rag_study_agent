"""
academic — вертикаль академических работ (курсовые/дипломные/самостоятельные).

Конвейер AcademicWriter: источники -> RAG -> план -> разделы (grounded) ->
сборка -> экспорт (Markdown/DOCX/PDF).
"""

from .writer import AcademicWriter
from . import export
from .methodology import RequirementsSpec, check_compliance, extract_spec

__all__ = [
    "AcademicWriter",
    "export",
    "RequirementsSpec",
    "extract_spec",
    "check_compliance",
]
