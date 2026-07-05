"""
Рецензент работы — LLM-контролёр качества (по умолчанию Gemini, тир "review").

Отделён от генератора: рецензент НЕ пишет текст, а оценивает готовую часть на
соответствие теме, научному стилю и требованиям методички, и выдаёт вердикт
с конкретными указаниями на доработку. Генератор (writer) по этому вердикту
перегенерирует слабые части (цикл «згенерував → рецензія → доробка»).

  * ``review_part``  — оценить одну часть -> вердикт {ok, score, issues, fix_instruction}.
  * ``review_work``  — прогнать все части готовой работы -> сводный отчёт.

Рецензент дополняет ДЕТЕРМИНИРОВАННУЮ проверку из ``methodology.check_compliance``:
там — структура/лимиты/формат, здесь — качество/глубина/релевантность.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

_SYSTEM = (
    "Ти суворий, але справедливий науковий рецензент. Перевіряєш ЧАСТИНУ "
    "навчальної роботи на відповідність темі, науковий стиль, глибину, "
    "звʼязність і дотримання вимог методички. Не переписуєш текст — лише "
    "оцінюєш і даєш конкретні вказівки. Відповідаєш СТРОГО валідним JSON."
)


def _parse_verdict(raw: str) -> Dict[str, Any]:
    """Разобрать JSON-вердикт рецензента. Fail-open: при ошибке — ok=True."""
    try:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end < 0:
            raise ValueError("нет JSON")
        data = json.loads(raw[start:end + 1])
    except Exception:  # noqa: BLE001 — не блокируем конвейер из-за рецензента
        return {"ok": True, "score": None, "issues": [], "fix_instruction": "",
                "raw": (raw or "")[:200]}
    score = data.get("score")
    try:
        score = int(score) if score is not None else None
    except (TypeError, ValueError):
        score = None
    return {
        "ok": bool(data.get("ok", True)),
        "score": score,
        "issues": [str(x) for x in (data.get("issues") or [])][:8],
        "fix_instruction": str(data.get("fix_instruction") or "").strip(),
    }


def review_part(
    gateway,
    *,
    part: str,
    text: str,
    topic: str,
    rules_hint: str = "",
    min_score: int = 70,
    tier: str = "review",
) -> Dict[str, Any]:
    """Оценить одну часть работы. Возвращает вердикт с указаниями на доработку.

    ``ok`` — часть достаточно хороша; иначе нужна доработка по ``fix_instruction``.
    ``min_score`` подсказывает рецензенту порог приёмки.
    """
    if not (text or "").strip():
        return {"ok": False, "score": 0, "issues": ["частина порожня"],
                "fix_instruction": "написати змістовний текст частини"}

    prompt = (
        f"Тема роботи: {topic}\n"
        f"Частина, яку оцінюєш: «{part}»\n"
    )
    if rules_hint:
        prompt += f"Вимоги методички (перевір їх дотримання): {rules_hint}\n"
    prompt += (
        f"\nТекст частини:\n\"\"\"\n{text[:6000]}\n\"\"\"\n\n"
        f"Оціни якість (0–100). Прийнятно від {min_score}. "
        "Перевір: відповідність темі й частині, науковий стиль, глибину, "
        "звʼязність, відсутність води й вигадок, дотримання вимог методички.\n"
        'Поверни ТІЛЬКИ JSON: {"ok":true|false,"score":ціле_0_100,'
        '"issues":["стислі зауваження"],"fix_instruction":"що саме виправити, стисло і конкретно"}'
    )
    raw = gateway.chat(prompt, system=_SYSTEM, tier=tier)
    verdict = _parse_verdict(raw)
    # Согласуем ok со score, если модель дала число, но забыла флаг.
    if verdict["score"] is not None:
        verdict["ok"] = verdict["ok"] and verdict["score"] >= min_score
    return verdict


def review_work(
    gateway,
    doc: Dict[str, Any],
    *,
    rules_hint: str = "",
    min_score: int = 70,
    tier: str = "review",
    topic: Optional[str] = None,
) -> Dict[str, Any]:
    """Прогнать рецензию по всем частям готовой работы (doc из writer)."""
    topic = topic or (doc.get("meta") or {}).get("topic", "")
    parts: List[tuple] = [("Вступ", doc.get("intro", ""))]
    for s in doc.get("sections", []) or []:
        if s.get("subsections"):
            for sub in s["subsections"]:
                parts.append((f"{sub['number']} {sub['title']}", sub.get("body", "")))
        else:
            parts.append((f"{s['number']} {s['title']}", s.get("body", "")))
    parts.append(("Висновки", doc.get("conclusions", "")))

    results: List[Dict[str, Any]] = []
    for name, text in parts:
        if not (text or "").strip():
            continue
        v = review_part(gateway, part=name, text=text, topic=topic,
                        rules_hint=rules_hint, min_score=min_score, tier=tier)
        results.append({"part": name, **v})
    return {
        "ok": all(r["ok"] for r in results),
        "needs_rework": [r["part"] for r in results if not r["ok"]],
        "parts": results,
    }
