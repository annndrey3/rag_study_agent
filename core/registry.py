"""
Сборка реестра скилов по умолчанию.

  * Детерминированные скилы: обёртки над всеми processor-операциями
    (файловый движок — конвертация, PDF, OCR, изображения).
  * LLM-скилы: примеры интеллектуальных способностей поверх LLM-шлюза
    (пересказ, академический конвейер, планировщик сайтов).

Новые способности добавляются регистрацией новых скилов — ядро не меняется.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .academic import AcademicWriter, extract_spec, review_part
from .llm import LLMGateway
from .proc import import_processor
from .rag import RagService
from .skills import Skill, SkillRegistry


# Человеко-понятные описания операций для манифеста.
_OP_DESC = {
    "convert": "Любой документ -> Markdown/текст",
    "pdf.merge": "Склеить несколько PDF в один",
    "pdf.split": "Разбить PDF на страницы/диапазоны",
    "pdf.delete_pages": "Удалить страницы из PDF",
    "pdf.rotate": "Повернуть страницы PDF",
    "pdf.extract_text": "Извлечь текст из PDF",
    "pdf.extract_images": "Извлечь изображения из PDF",
    "pdf.to_images": "Отрендерить страницы PDF в PNG",
    "pdf.compress": "Сжать PDF",
    "pdf.watermark": "Наложить водяной знак",
    "pdf.encrypt": "Зашифровать PDF паролем",
    "pdf.decrypt": "Снять пароль с PDF",
    "pdf.repair": "Починить/линеаризовать PDF",
    "pdf.info": "Метаданные и статистика PDF",
    "ocr.pdf": "Добавить текстовый слой в скан (OCR)",
    "ocr.image": "Распознать текст на изображении",
    "image.convert": "Сменить формат изображения",
    "image.resize": "Изменить размер изображения",
    "image.compress": "Пересжать изображение",
    "image.to_pdf": "Собрать изображения в PDF",
}

_OP_CATEGORY = {
    "convert": "convert",
    "ocr.pdf": "ocr", "ocr.image": "ocr",
    "image.convert": "image", "image.resize": "image",
    "image.compress": "image", "image.to_pdf": "image",
}


def _register_processor_skills(reg: SkillRegistry) -> None:
    processor = import_processor()
    JobSpec = processor.JobSpec
    dispatch = processor.dispatch

    def make_handler(op_name: str):
        def handler(inputs=None, output=None, output_dir=None,
                    params=None, workspace="."):
            spec = JobSpec(
                operation=op_name,
                inputs=list(inputs or []),
                output=output,
                output_dir=output_dir,
                params=params or {},
                workspace=workspace,
            )
            return dispatch(spec).to_dict()
        return handler

    for op_name in sorted(processor.OPERATIONS):
        category = _OP_CATEGORY.get(op_name, "pdf" if op_name.startswith("pdf.") else "file")
        reg.register(Skill(
            name=op_name,
            description=_OP_DESC.get(op_name, op_name),
            handler=make_handler(op_name),
            category=category,
            tier=None,  # детерминированный
            params={"inputs": "list", "output": "str?", "params": "dict?"},
            source="processor",
        ))


# --------------------------------------------------------------------------- #
# LLM-скилы (примеры). Привязаны к переданному шлюзу.
# --------------------------------------------------------------------------- #
def _register_llm_skills(reg: SkillRegistry, gw: LLMGateway) -> None:

    def summarize(text: str, tier: str = "fast") -> str:
        return gw.chat(
            f"Кратко и по делу перескажи текст на его языке:\n\n{text}",
            system="Ты помощник, делающий сжатые точные конспекты.",
            tier=tier,
        )

    def outline(topic: str, sources: str = "", tier: str = "quality") -> str:
        prompt = f"Тема работы: {topic}\n"
        if sources:
            prompt += f"Опорные материалы:\n{sources}\n"
        prompt += "Составь структурированный план (оглавление) академической работы."
        return gw.chat(
            prompt,
            system="Ты научный руководитель. Составляешь чёткие планы работ "
                   "(введение, разделы, выводы, список литературы).",
            tier=tier,
        )

    def draft_section(title: str, context: str = "", tier: str = "fast") -> str:
        return gw.chat(
            f"Напиши раздел «{title}» академической работы.\n"
            f"Контекст/источники:\n{context}",
            system="Ты academic writer. Пишешь связно, в научном стиле, без воды.",
            tier=tier,
        )

    def web_plan(brief: str, tier: str = "quality") -> str:
        return gw.chat(
            f"Бриф сайта: {brief}\n"
            "Верни JSON-план: страницы, блоки, стек, структуру файлов.",
            system="Ты веб-архитектор. Отвечаешь только JSON.",
            tier=tier,
        )

    reg.register(Skill("text.summarize", "Сжатый пересказ текста", summarize,
                       category="text", tier="fast",
                       params={"text": "str", "tier": "str?"}, source="llm"))
    reg.register(Skill("academic.outline", "План академической работы", outline,
                       category="academic", tier="quality",
                       params={"topic": "str", "sources": "str?"}, source="llm"))
    reg.register(Skill("academic.draft_section", "Черновик раздела работы", draft_section,
                       category="academic", tier="fast",
                       params={"title": "str", "context": "str?"}, source="llm"))
    reg.register(Skill("web.plan", "Архитектурный план сайта (JSON)", web_plan,
                       category="web", tier="quality",
                       params={"brief": "str"}, source="llm"))


# --------------------------------------------------------------------------- #
# RAG-скилы (ингестия + поиск + ответ). Привязаны к общему RagService.
# --------------------------------------------------------------------------- #
def _register_rag_skills(reg: SkillRegistry, rag: RagService) -> None:

    def ingest(path: str, collection: str = "default", workspace: str = "."):
        return rag.ingest_file(path, collection=collection, workspace=workspace)

    def ingest_folder(folder: str = ".", collection: str = "default", workspace: str = "."):
        return rag.ingest_folder(folder, collection=collection, workspace=workspace)

    def search(query: str, collection: str = "default", top_k: int = 5):
        return rag.search(query, collection=collection, top_k=int(top_k))

    def query(query: str, collection: str = "default", top_k: int = 5, tier: str = "quality"):
        return rag.answer(query, collection=collection, top_k=int(top_k), tier=tier)

    reg.register(Skill("rag.ingest", "Загрузить файл в векторную базу", ingest,
                       category="rag", tier=None,
                       params={"path": "str", "collection": "str?", "workspace": "str?"},
                       source="custom"))
    reg.register(Skill("rag.ingest_folder", "Загрузить папку в векторную базу", ingest_folder,
                       category="rag", tier=None,
                       params={"folder": "str?", "collection": "str?", "workspace": "str?"},
                       source="custom"))
    reg.register(Skill("rag.search", "Найти релевантные фрагменты (без LLM)", search,
                       category="rag", tier=None,
                       params={"query": "str", "collection": "str?", "top_k": "int?"},
                       source="custom"))
    reg.register(Skill("rag.query", "Ответ по базе с цитированием источников", query,
                       category="rag", tier="quality",
                       params={"query": "str", "collection": "str?", "top_k": "int?"},
                       source="llm"))


# --------------------------------------------------------------------------- #
# Академическая вертикаль (курсовые/дипломные): источники -> план -> разделы
# (grounded в RAG) -> экспорт DOCX/PDF.
# --------------------------------------------------------------------------- #
def _register_academic_pipeline(reg: SkillRegistry, gw: LLMGateway, rag: RagService) -> None:
    writer = AcademicWriter(gw, rag)

    def write(topic: str, work_type: str = "курсова", sources=None,
              collection: str = "coursework", meta=None, formats=None,
              methodology=None, review=False, max_revisions=1, workspace: str = "."):
        return writer.write(
            topic, work_type=work_type, sources=sources, collection=collection,
            workspace=workspace, meta=meta, formats=formats or ["md", "docx"],
            out_dir=workspace, methodology=methodology,
            review=bool(review), max_revisions=int(max_revisions),
        )

    def read_methodology(path: str, workspace: str = "."):
        m = Path(path) if Path(path).is_absolute() else Path(workspace) / path
        if not m.exists():
            raise FileNotFoundError(f"Методичку не знайдено: {m}")
        return extract_spec(writer._read_text(str(m)), gw).to_dict()

    def review(topic: str, part: str, text: str, min_score: int = 70):
        return review_part(gw, part=part, text=text, topic=topic, min_score=int(min_score))

    reg.register(Skill(
        "academic.write",
        "Украинская академработа целиком: тип -> титул -> Вступ -> розділи/підрозділи -> Висновки -> джерела -> DOCX/PDF. "
        "С methodology= правила берутся строго из методички + отчёт о соответствии.",
        write, category="academic", tier="quality",
        params={"topic": "str", "work_type": "реферат|курсова|дипломна|самостійна",
                "sources": "str? (папка/файл з матеріалами)", "collection": "str?",
                "meta": "dict? (university/faculty/author/supervisor/...)",
                "formats": "list?",
                "methodology": "str? (файл методички -> строгі правила й перевірка)",
                "review": "bool? (рецензія Gemini + доробка слабких частин)",
                "max_revisions": "int? (скільки разів доробляти, типово 1)",
                "workspace": "str?"},
        source="llm",
    ))
    reg.register(Skill(
        "academic.methodology",
        "Прочитати методичку і повернути витягнуті правила (специфікацію) — перевірити, як модель зрозуміла вимоги",
        read_methodology, category="academic", tier="quality",
        params={"path": "str (файл методички)", "workspace": "str?"},
        source="llm",
    ))
    reg.register(Skill(
        "academic.review",
        "Рецензія однієї частини роботи (Gemini): вердикт ok/score + що доробити",
        review, category="academic", tier="review",
        params={"topic": "str", "part": "str (назва частини)", "text": "str",
                "min_score": "int? (поріг приймання, типово 70)"},
        source="llm",
    ))


# --------------------------------------------------------------------------- #
def build_registry(gateway: Optional[LLMGateway] = None) -> SkillRegistry:
    """Собрать реестр: processor + LLM + RAG + академическая вертикаль."""
    gw = gateway or LLMGateway()
    rag = RagService(gw)
    reg = SkillRegistry()
    _register_processor_skills(reg)
    _register_llm_skills(reg, gw)
    _register_rag_skills(reg, rag)
    _register_academic_pipeline(reg, gw, rag)
    return reg
