"""
AcademicWriter — сквозной конвейер украинской академической работы.

Учитывает тип работы (реферат/курсова/дипломна), формирует:
  * титульний аркуш;
  * Вступ (актуальність, мета, завдання, об'єкт, предмет);
  * нумеровані розділи з підрозділами (grounded у RAG, з контролем обсягу);
  * Висновки;
  * Список використаних джерел (спроба формату ДСТУ 8302:2015).
Экспорт: Markdown / DOCX / PDF.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

# Ведущая нумерация/маркеры, которые модель иногда добавляет в названия.
_LEADING_NUM = re.compile(r"^\s*(?:розділ|підрозділ)?\s*\d+(?:[.\)]\d+)*[.\)]?\s+", re.IGNORECASE)
_LEADING_BULLET = re.compile(r"^\s*[-–—•*]\s+")


def _clean_title(title: str) -> str:
    """Убрать ведущую нумерацию/маркеры из названия раздела."""
    t = str(title).strip().strip('"').strip()
    t = _LEADING_BULLET.sub("", t)
    t = _LEADING_NUM.sub("", t)
    return t.strip() or str(title).strip()

from ..llm import LLMGateway
from ..proc import import_processor
from ..rag import RagService
from . import export
from .methodology import RequirementsSpec, check_compliance, extract_spec
from .reviewer import review_part
from .templates import (
    DEFAULT_META,
    WORK_TYPES,
    build_title_page,
    normalize_work_type,
)


class AcademicWriter:
    def __init__(
        self,
        gateway: Optional[LLMGateway] = None,
        rag: Optional[RagService] = None,
    ) -> None:
        self.gateway = gateway or LLMGateway()
        self.rag = rag or RagService(self.gateway)

    # ------------------------------------------------------------------ #
    def _rag_context(self, query: str, collection: str, top_k: int = 4) -> str:
        try:
            hits = self.rag.search(query, collection=collection, top_k=top_k)
            return "\n\n".join(f"[{h['source']}] {h['text']}" for h in hits)
        except Exception:  # noqa: BLE001
            return ""

    # ------------------------------------------------------------------ #
    def plan(self, topic: str, collection: str, spec: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Структурированный план: список розділів з підрозділами."""
        n = spec["n_sections"]
        sub = spec["subsections_per_section"]
        context = self._rag_context(topic, collection, top_k=5)

        prompt = f"Тема роботи: {topic}\nТип: {spec['label']}\n"
        if context:
            prompt += f"\nФрагменти джерел:\n{context[:1500]}\n"
        prompt += (
            f"\nСклади план з {n} основних розділів"
            + (f", по {sub} підрозділи в кожному" if sub else "")
            + ". Не додавай Вступ і Висновки (вони окремо).\n"
            'Поверни ТІЛЬКИ JSON: {"sections":[{"title":"...",'
            '"subsections":["...","..."]}]}'
        )
        try:
            raw = self.gateway.chat(
                prompt,
                system="Ти науковий керівник. Відповідаєш строго валідним JSON.",
                tier="quality",
            )
            start, end = raw.find("{"), raw.rfind("}")
            data = json.loads(raw[start:end + 1])
            sections = data.get("sections", [])
            out: List[Dict[str, Any]] = []
            for i, s in enumerate(sections[:n], start=1):
                subs = [_clean_title(x) for x in (s.get("subsections") or [])][:sub] if sub else []
                out.append({"number": str(i), "title": _clean_title(s.get("title", f"Розділ {i}")),
                            "subsections": subs})
            if out:
                return out
        except Exception:  # noqa: BLE001
            pass
        # Фолбэк
        return [{"number": str(i), "title": f"Розділ {i}",
                 "subsections": [f"Підрозділ {i}.{j}" for j in range(1, sub + 1)] if sub else []}
                for i in range(1, n + 1)]

    # ------------------------------------------------------------------ #
    def _draft(self, topic: str, unit_title: str, collection: str, words: int,
               rules_hint: str = "") -> str:
        context = self._rag_context(unit_title, collection)
        prompt = (
            f"Робота на тему «{topic}».\n"
            f"Напиши текст для частини «{unit_title}» у науковому стилі, "
            f"обсягом приблизно {words} слів, зв'язно, без води.\n"
        )
        if rules_hint:
            prompt += f"\nСувора вимога методички (дотримуйся неухильно):\n{rules_hint}\n"
        if context:
            prompt += f"\nСпирайся ТІЛЬКИ на ці джерела (не вигадуй фактів):\n{context}\n"
        return self.gateway.chat(
            prompt,
            system="Ти academic writer. Пишеш академічний текст українською мовою, "
                   "суворо за вимогами методички.",
            tier=os.getenv("LLM_SECTION_TIER", "fast"),
        ).strip()

    @staticmethod
    def _read_text(path: str) -> str:
        """Прочитать методичку в текст (Markdown-конвертация при необходимости)."""
        p = Path(path)
        if p.suffix.lower() in {".md", ".markdown", ".txt"}:
            return p.read_text(encoding="utf-8", errors="ignore")
        return import_processor().convert.to_markdown(str(p))

    @staticmethod
    def _rules_hint(rules: Optional[RequirementsSpec]) -> str:
        """Короткая строка ключевых количественных/прочих требований для промпта."""
        if not rules:
            return ""
        bits: List[str] = [f"{k}: не менше {v}" for k, v in (rules.quantitative or {}).items()]
        bits += [n for n in (rules.raw_notes or [])[:4]]
        return "; ".join(b for b in bits if b)

    def intro(self, topic: str, collection: str, spec: Dict[str, Any],
              rules: Optional[RequirementsSpec] = None) -> str:
        context = self._rag_context(topic, collection, top_k=5)
        parts = (
            rules.required_intro_parts if rules and rules.required_intro_parts
            else ["актуальність теми", "мету роботи", "завдання (3–5 пунктів)",
                  "об'єкт", "предмет дослідження"]
        )
        prompt = (
            f"Напиши розділ «Вступ» для роботи «{topic}» ({spec['label']}) українською.\n"
            f"Обов'язково розкрий: {', '.join(parts)}.\n"
        )
        if rules and rules.intro_pages:
            pages = rules.intro_pages
            prompt += f"Обсяг Вступу: {pages[0]}–{pages[-1]} сторінок.\n"
        if context:
            prompt += f"\nКонтекст джерел:\n{context[:1500]}\n"
        return self.gateway.chat(
            prompt, system="Ти науковий керівник. Пишеш якісний академічний Вступ українською.",
            tier="quality",
        ).strip()

    def conclusions(self, topic: str, sections: List[Dict[str, Any]], collection: str) -> str:
        titles = ", ".join(s["title"] for s in sections)
        prompt = (
            f"Напиши розділ «Висновки» для роботи «{topic}» українською.\n"
            f"Узагальни результати за розділами: {titles}.\n"
            "Сформулюй 3–5 підсумкових тез, без нових фактів."
        )
        return self.gateway.chat(
            prompt, system="Ти науковий керівник. Пишеш чіткі академічні висновки українською.",
            tier="quality",
        ).strip()

    def references(self, collection: str) -> List[str]:
        """Список джерел зі спробою формату ДСТУ 8302:2015."""
        try:
            store = self.rag.store(collection)
            sources = store.list_sources()
        except Exception:  # noqa: BLE001
            return []
        refs: List[str] = []
        for src in sources:
            sample = ""
            try:
                sample = store.first_text(src)[:600]
            except Exception:  # noqa: BLE001
                pass
            try:
                cite = self.gateway.chat(
                    f"Назва файлу-джерела: {src}\nПочаток тексту:\n{sample}\n\n"
                    "Сформуй один бібліографічний запис у форматі ДСТУ 8302:2015. "
                    "Якщо даних бракує — використай назву файлу. Поверни ТІЛЬКИ сам запис.",
                    system="Ти бібліограф. Відповідаєш одним рядком без пояснень.",
                    tier="fast",
                ).strip().strip('"')
                refs.append(cite or src)
            except Exception:  # noqa: BLE001
                refs.append(src)
        return refs

    # ------------------------------------------------------------------ #
    def _redraft(self, topic: str, unit_title: str, collection: str, words: int,
                 rules_hint: str, fix: str) -> str:
        """Перегенерировать часть с учётом замечаний рецензента."""
        hint = rules_hint
        if fix:
            hint = (hint + "; " if hint else "") + f"Врахуй зауваження рецензента: {fix}"
        return self._draft(topic, unit_title, collection, words, hint)

    def _review_and_revise(self, doc: Dict[str, Any], topic: str, rules_hint: str,
                           collection: str, words: int, *, max_revisions: int = 1,
                           min_score: int = 70) -> Dict[str, Any]:
        """Рецензировать части работы (Gemini) и переписать слабые.

        Каждая часть = отдельная проверка «подагентом»-рецензентом; при вердикте
        «на доработку» часть перегенерируется по указаниям, до max_revisions раз.
        """
        editable = [("Вступ", lambda: doc["intro"],
                     lambda t: doc.__setitem__("intro", t))]
        for s in doc.get("sections", []) or []:
            if s.get("subsections"):
                for sub in s["subsections"]:
                    editable.append((
                        f"{sub['number']} {sub['title']}",
                        (lambda sub=sub: sub.get("body", "")),
                        (lambda t, sub=sub: sub.__setitem__("body", t)),
                    ))
            else:
                editable.append((
                    f"{s['number']} {s['title']}",
                    (lambda s=s: s.get("body", "")),
                    (lambda t, s=s: s.__setitem__("body", t)),
                ))
        editable.append(("Висновки", lambda: doc["conclusions"],
                         lambda t: doc.__setitem__("conclusions", t)))

        report: List[Dict[str, Any]] = []
        for name, get, set_ in editable:
            text = get()
            if not (text or "").strip():
                continue
            attempts: List[Dict[str, Any]] = []
            verdict: Dict[str, Any] = {"ok": True}
            for attempt in range(max_revisions + 1):
                verdict = review_part(self.gateway, part=name, text=text, topic=topic,
                                      rules_hint=rules_hint, min_score=min_score)
                attempts.append({"attempt": attempt, "ok": verdict["ok"],
                                 "score": verdict["score"], "issues": verdict["issues"]})
                if verdict["ok"] or attempt == max_revisions:
                    break
                text = self._redraft(topic, name, collection, words, rules_hint,
                                     verdict["fix_instruction"])
                set_(text)
            report.append({"part": name, "final_ok": verdict["ok"], "attempts": attempts})
        return {
            "ok": all(r["final_ok"] for r in report),
            "still_weak": [r["part"] for r in report if not r["final_ok"]],
            "parts": report,
        }

    # ------------------------------------------------------------------ #
    def write(
        self,
        topic: str,
        work_type: str = "курсова",
        sources: Optional[str] = None,
        collection: str = "coursework",
        workspace: str = ".",
        meta: Optional[Dict[str, Any]] = None,
        formats: Sequence[str] = ("md", "docx"),
        out_dir: Optional[str] = None,
        methodology: Optional[str] = None,
        review: bool = False,
        max_revisions: int = 1,
        min_score: int = 70,
    ) -> Dict[str, Any]:
        wt = normalize_work_type(work_type)
        spec = WORK_TYPES[wt]
        meta = {**DEFAULT_META, **(meta or {})}

        # 0. Методичка -> спецификация правил (НЕ в контент-RAG: это правила).
        rules: Optional[RequirementsSpec] = None
        if methodology:
            m_path = Path(methodology) if Path(methodology).is_absolute() else Path(workspace) / methodology
            if m_path.exists():
                rules = extract_spec(self._read_text(str(m_path)), self.gateway)
        rules_hint = self._rules_hint(rules)

        # 1. Ингестия источников
        ingested = None
        if sources:
            src_path = Path(sources) if Path(sources).is_absolute() else Path(workspace) / sources
            if src_path.is_dir():
                ingested = self.rag.ingest_folder(str(src_path), collection=collection)
            elif src_path.is_file():
                ingested = self.rag.ingest_file(str(src_path), collection=collection)

        # 2. План: из методички (жёстко) либо генеративный/шаблонный.
        if rules and rules.required_sections:
            sections = [
                {"number": str(i), "title": _clean_title(t), "subsections": []}
                for i, t in enumerate(rules.required_sections, start=1)
            ]
        else:
            sections = self.plan(topic, collection, spec)

        # 3. Наполнение
        intro_text = self.intro(topic, collection, spec, rules=rules)
        words = spec["words_per_unit"]
        for sec in sections:
            if sec["subsections"]:
                sec["body"] = ""
                subs = []
                for j, sub_title in enumerate(sec["subsections"], start=1):
                    number = f"{sec['number']}.{j}"
                    body = self._draft(topic, sub_title, collection, words, rules_hint)
                    subs.append({"number": number, "title": sub_title, "body": body})
                sec["subsections"] = subs
            else:
                sec["body"] = self._draft(topic, sec["title"], collection, words, rules_hint)
        conclusions_text = self.conclusions(topic, sections, collection)
        references = self.references(collection)

        # 4. Сборка документа (formatting -> экспорт применяет его детерминированно)
        doc = {
            "meta": {**meta, "work_type": wt, "topic": topic},
            "title_page": build_title_page(meta, spec["label"], topic),
            "intro": intro_text,
            "sections": sections,
            "conclusions": conclusions_text,
            "references": references,
            "formatting": rules.formatting if rules else None,
        }

        # 4.5 Рецензия (Gemini, тир review) + доработка слабых частей
        review_report = None
        if review:
            review_report = self._review_and_revise(
                doc, topic, rules_hint, collection, spec["words_per_unit"],
                max_revisions=max_revisions, min_score=min_score,
            )

        # 5. Проверка соответствия методичке (после доработки)
        compliance = check_compliance(doc, rules) if rules else None

        # 6. Экспорт
        stem = "".join(c if c.isalnum() or c in " -_" else "_" for c in topic)[:60].strip() or "work"
        out_dir = out_dir or workspace
        files = export.export_work(doc, out_dir, stem, formats=formats)

        return {
            "topic": topic,
            "work_type": wt,
            "collection": collection,
            "ingested": ingested,
            "methodology": rules.to_dict() if rules else None,
            "compliance": compliance,
            "review": review_report,
            "outline": [
                {"number": s["number"], "title": s["title"],
                 "subsections": [x["title"] for x in s["subsections"]] if s["subsections"] else []}
                for s in sections
            ],
            "references": references,
            "files": files,
        }
