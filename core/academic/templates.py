"""
Шаблоны украинских академических работ: типы работ, титульный лист, структура.

Ориентировано на украинские вузовские требования: титульний аркуш, Зміст,
Вступ (актуальність, мета, завдання, об'єкт, предмет), нумеровані розділи з
підрозділами, Висновки, Список використаних джерел (ДСТУ 8302:2015).
"""

from __future__ import annotations

from typing import Any, Dict

# Тип работы -> параметры структуры.
WORK_TYPES: Dict[str, Dict[str, Any]] = {
    "реферат": {
        "label": "РЕФЕРАТ",
        "n_sections": 3,
        "subsections_per_section": 0,   # без підрозділів
        "words_per_unit": 300,
        "has_appendices": False,
    },
    "курсова": {
        "label": "КУРСОВА РОБОТА",
        "n_sections": 2,                # теоретичний + практичний розділи
        "subsections_per_section": 2,
        "words_per_unit": 400,
        "has_appendices": True,
    },
    "дипломна": {
        "label": "ДИПЛОМНА РОБОТА",
        "n_sections": 3,
        "subsections_per_section": 3,
        "words_per_unit": 500,
        "has_appendices": True,
    },
    "самостійна": {
        "label": "САМОСТІЙНА РОБОТА",
        "n_sections": 2,
        "subsections_per_section": 0,
        "words_per_unit": 300,
        "has_appendices": False,
    },
}

# Значения метаданных по умолчанию (плейсхолдеры — студент заполняет).
DEFAULT_META = {
    "university": "[Назва закладу вищої освіти]",
    "faculty": "[Факультет]",
    "department": "[Кафедра]",
    "discipline": "[Назва дисципліни]",
    "author": "[Прізвище, ім'я студента, група]",
    "supervisor": "[Науковий керівник]",
    "city": "[Місто]",
    "year": "[Рік]",
}


def normalize_work_type(work_type: str) -> str:
    wt = (work_type or "").strip().lower()
    aliases = {
        "курсовая": "курсова", "курсовая работа": "курсова", "coursework": "курсова",
        "дипломная": "дипломна", "диплом": "дипломна", "diploma": "дипломна",
        "бакалаврська": "дипломна", "реферат": "реферат", "abstract": "реферат",
        "самостоятельная": "самостійна", "самостійна": "самостійна",
    }
    wt = aliases.get(wt, wt)
    return wt if wt in WORK_TYPES else "курсова"


def build_title_page(meta: Dict[str, Any], work_label: str, topic: str) -> str:
    """Собрать текст титульного листа (украинский стандарт)."""
    m = {**DEFAULT_META, **{k: v for k, v in meta.items() if v}}
    return (
        "МІНІСТЕРСТВО ОСВІТИ І НАУКИ УКРАЇНИ\n"
        f"{m['university']}\n"
        f"{m['faculty']}\n"
        f"Кафедра {m['department']}\n\n\n"
        f"{work_label}\n"
        f"з дисципліни «{m['discipline']}»\n"
        f"на тему: «{topic}»\n\n\n"
        f"Виконав(-ла): {m['author']}\n"
        f"Науковий керівник: {m['supervisor']}\n\n\n"
        f"{m['city']} — {m['year']}"
    )
