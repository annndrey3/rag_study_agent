"""
Работа с методическими указаниями (методичкой) как с НАБОРОМ ПРАВИЛ.

Ключевая идея: методичка — это не контент для RAG, а свод требований, которым
работа обязана соответствовать. Поэтому здесь:

  * ``extract_spec`` — LLM (тир quality) вычитывает методичку и возвращает
    структурированную спецификацию требований (``RequirementsSpec``). Её можно
    показать пользователю: «вот как модель поняла правила».
  * ``check_compliance`` — ДЕТЕРМИНИРОВАННО сверяет готовую работу со
    спецификацией и возвращает отчёт «правило → виконано/порушено» с деталями.

Спецификация также используется генератором (writer): задаёт список разделов,
объёмы и ограничения, которые внедряются в промпты как жёсткие требования.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

# ~символов на страницу А4 при Times New Roman 14 / інтервал 1.5.
_CHARS_PER_PAGE = 1900


@dataclass
class RequirementsSpec:
    """Структурированные требования из методички (машинопроверяемые)."""
    work_kind: str = "курсова"
    # Упорядоченные заголовки ОСНОВНЫХ разделов (без Вступу/Висновків/джерел).
    required_sections: List[str] = field(default_factory=list)
    min_sections: int = 0
    max_sections: int = 0
    page_limit: Optional[int] = None
    intro_pages: Optional[List[int]] = None          # [min, max]
    # Обязательные смысловые части Вступу (актуальність, новизна, ...).
    required_intro_parts: List[str] = field(default_factory=list)
    # Количественные требования: метка -> минимум (напр. {"SQL-запити": 10}).
    quantitative: Dict[str, int] = field(default_factory=dict)
    # Форматирование: font/size/line_spacing/margins_cm(top,bottom,left,right)/...
    formatting: Dict[str, Any] = field(default_factory=dict)
    citation_order: str = ""
    raw_notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RequirementsSpec":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in (data or {}).items() if k in known})


# Форматирование по умолчанию — из Додатку А методички БДВІ (украинский стандарт).
DEFAULT_FORMATTING: Dict[str, Any] = {
    "font": "Times New Roman",
    "size_pt": 14,
    "line_spacing": 1.5,
    # поля в см: верх, низ, лево, право
    "margins_cm": {"top": 1.5, "bottom": 1.5, "left": 1.0, "right": 2.5},
    "heading_upper": True,       # заголовки розділів прописними
    "heading_bold": True,
    "heading_center": True,
}


# --------------------------------------------------------------------------- #
# Извлечение спецификации из методички (LLM)
# --------------------------------------------------------------------------- #
_EXTRACT_SYSTEM = (
    "Ти аналітик методичних вказівок. Уважно читаєш методичку до навчальної "
    "роботи і виділяєш ПЕРЕВІРЮВАНІ вимоги. Відповідаєш СТРОГО валідним JSON."
)

_EXTRACT_SCHEMA_HINT = (
    '{"work_kind":"курсова|дипломна|реферат",'
    '"required_sections":["точні назви основних розділів за порядком"],'
    '"min_sections":ціле,"max_sections":ціле,'
    '"page_limit":ціле_або_null,"intro_pages":[min,max]_або_null,'
    '"required_intro_parts":["актуальність","мета","завдання","обʼєкт","предмет",...],'
    '"quantitative":{"мітка":мінімум,...},'
    '"citation_order":"опис порядку джерел",'
    '"raw_notes":["інші важливі правила стисло"]}'
)


def extract_spec(methodology_text: str, gateway, *, tier: str = "quality") -> RequirementsSpec:
    """Вычитать методичку и вернуть структурированную спецификацию требований.

    При недоступности/ошибке LLM возвращает пустую спецификацию с формати-
    рованием по умолчанию (генератор тогда откатится на встроенные шаблоны).
    """
    text = (methodology_text or "").strip()
    if not text:
        return RequirementsSpec(formatting=dict(DEFAULT_FORMATTING))

    prompt = (
        "Ось текст методички. Виділи перевірювані вимоги до роботи.\n\n"
        f"=== МЕТОДИЧКА ===\n{text[:12000]}\n=== КІНЕЦЬ ===\n\n"
        "Поверни ТІЛЬКИ JSON за схемою (без пояснень):\n"
        f"{_EXTRACT_SCHEMA_HINT}\n"
        "Якщо якогось значення в методичці немає — став null або порожній список."
    )
    try:
        raw = gateway.chat(prompt, system=_EXTRACT_SYSTEM, tier=tier)
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end < 0:
            raise ValueError("у відповіді немає JSON")
        data = json.loads(raw[start:end + 1])
    except Exception:  # noqa: BLE001 — без методички работаем на шаблонах
        return RequirementsSpec(formatting=dict(DEFAULT_FORMATTING))

    spec = RequirementsSpec.from_dict(data)
    # Форматирование методичка описывает прозой — берём проверенный дефолт,
    # поверх кладём то, что модель извлекла явно.
    spec.formatting = {**DEFAULT_FORMATTING, **(spec.formatting or {})}
    # Санитария количеств: только положительные целые.
    spec.quantitative = {
        str(k): int(v) for k, v in (spec.quantitative or {}).items()
        if isinstance(v, (int, float)) and int(v) > 0
    }
    return spec


# --------------------------------------------------------------------------- #
# Проверка соответствия (детерминированная)
# --------------------------------------------------------------------------- #
_WORD = re.compile(r"[^\wʼ'\-]+", re.UNICODE)


def _norm_tokens(s: str) -> set:
    return {t for t in _WORD.split((s or "").lower()) if len(t) > 2}


def _title_matches(required: str, candidates: List[str]) -> bool:
    """Раздел из методички считается покрытым, если какой-то сгенерированный
    заголовок достаточно близок по словам (Jaccard) или является подстрокой."""
    req_n = " ".join(sorted(_norm_tokens(required)))
    req_set = _norm_tokens(required)
    if not req_set:
        return True
    for cand in candidates:
        cand_low = (cand or "").lower()
        if req_n and (req_n in cand_low or cand_low in required.lower()):
            return True
        cand_set = _norm_tokens(cand)
        if not cand_set:
            continue
        inter = len(req_set & cand_set)
        union = len(req_set | cand_set)
        if union and inter / union >= 0.4:
            return True
    return False


def _full_text(doc: Dict[str, Any]) -> str:
    parts = [doc.get("intro", "")]
    for s in doc.get("sections", []) or []:
        parts.append(s.get("title", ""))
        parts.append(s.get("body", ""))
        for sub in s.get("subsections") or []:
            parts.append(sub.get("title", ""))
            parts.append(sub.get("body", ""))
    parts.append(doc.get("conclusions", ""))
    return "\n".join(p for p in parts if p)


def _check(rule: str, ok: bool, detail: str, *, confidence: str = "high") -> Dict[str, Any]:
    return {"rule": rule, "ok": bool(ok), "detail": detail, "confidence": confidence}


def check_compliance(doc: Dict[str, Any], spec: RequirementsSpec) -> Dict[str, Any]:
    """Сверить готовую работу (doc из writer) со спецификацией методички.

    Возвращает {passed, total, ok, checks:[...]}. Проверки структурные —
    детерминированные (высокая уверенность); количественные по тексту —
    эвристические (confidence="low"), т.к. считаются по ключевым словам.
    """
    checks: List[Dict[str, Any]] = []

    gen_titles = [s.get("title", "") for s in doc.get("sections", []) or []]
    gen_titles += [
        sub.get("title", "")
        for s in doc.get("sections", []) or []
        for sub in (s.get("subsections") or [])
    ]
    full = _full_text(doc)
    full_low = full.lower()

    # 1. Обязательные основные разделы (по порядку — проверяем наличие).
    for req in spec.required_sections or []:
        ok = _title_matches(req, gen_titles)
        checks.append(_check(
            f"Розділ «{req}»", ok,
            "присутній" if ok else "не знайдено серед згенерованих розділів",
        ))

    # 2. Количество основных разделов в диапазоне.
    n = len(doc.get("sections", []) or [])
    if spec.min_sections or spec.max_sections:
        lo = spec.min_sections or 1
        hi = spec.max_sections or max(lo, n)
        ok = lo <= n <= hi
        checks.append(_check(
            f"Кількість розділів {lo}–{hi}", ok, f"у роботі {n}",
        ))

    # 3. Обязательные части Вступу.
    intro_low = (doc.get("intro", "") or "").lower()
    for part in spec.required_intro_parts or []:
        key = part.lower().strip()
        ok = bool(key) and key[:6] in intro_low  # мягкое совпадение по корню
        checks.append(_check(
            f"Вступ містить «{part}»", ok,
            "згадано" if ok else "не виявлено у Вступі",
        ))

    # 4. Список джерел присутствует.
    refs = doc.get("references") or []
    checks.append(_check(
        "Перелік використаних джерел", bool(refs), f"джерел: {len(refs)}",
    ))

    # 5. Объём страниц в лимите (оценка по символам).
    if spec.page_limit:
        est = max(1, round(len(full) / _CHARS_PER_PAGE))
        ok = est <= spec.page_limit
        checks.append(_check(
            f"Обсяг ≤ {spec.page_limit} стор.", ok,
            f"оцінка ~{est} стор.", confidence="low",
        ))

    # 6. Количественные требования (эвристика по ключевым словам).
    for label, minimum in (spec.quantitative or {}).items():
        kw = next((w for w in _norm_tokens(label) if len(w) > 3), label.lower())
        count = full_low.count(kw)
        ok = count >= minimum
        checks.append(_check(
            f"{label}: ≥{minimum}", ok,
            f"згадувань «{kw}»: {count}", confidence="low",
        ))

    passed = sum(1 for c in checks if c["ok"])
    return {
        "passed": passed,
        "total": len(checks),
        "ok": passed == len(checks),
        "checks": checks,
    }
