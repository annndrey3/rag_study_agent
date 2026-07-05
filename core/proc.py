"""
Общий доступ к пакету ``processor`` (файловый движок из agents/study).

Пакет лежит не рядом с core, а в ``agents/study``; при необходимости путь
добавляется в ``sys.path``. Вынесено сюда, чтобы не дублировать эту логику
в registry и rag.
"""

from __future__ import annotations

import sys
from pathlib import Path


def import_processor():
    """Импортировать пакет processor, добавив его путь при необходимости."""
    try:
        import processor  # type: ignore
        return processor
    except ImportError:
        candidate = Path(__file__).resolve().parent.parent / "agents" / "study"
        if candidate.exists():
            sys.path.insert(0, str(candidate))
        import processor  # type: ignore
        return processor
