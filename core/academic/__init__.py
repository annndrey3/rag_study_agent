"""
academic — вертикаль академических работ (курсовые/дипломные/самостоятельные).

Конвейер AcademicWriter: источники -> RAG -> план -> разделы (grounded) ->
сборка -> экспорт (Markdown/DOCX/PDF).
"""

from .writer import AcademicWriter
from . import export
from .methodology import RequirementsSpec, check_compliance, extract_spec
from .reviewer import review_part, review_work

__all__ = [
    "AcademicWriter",
    "export",
    "RequirementsSpec",
    "extract_spec",
    "check_compliance",
    "review_part",
    "review_work",
]
