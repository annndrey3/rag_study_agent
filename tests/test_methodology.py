"""Тесты соответствия методичке (детерминированная часть, без LLM)."""

from core.academic.methodology import (
    DEFAULT_FORMATTING,
    RequirementsSpec,
    check_compliance,
)


def _doc():
    return {
        "intro": (
            "Обґрунтовано актуальність теми, сформульовано мета та завдання "
            "роботи, визначено об'єкт та предмет дослідження."
        ),
        "sections": [
            {"number": "1", "title": "Аналіз предметної області",
             "subsections": [], "body": "Текст аналізу предметної області. " * 20},
            {"number": "2", "title": "Проектування бази даних",
             "subsections": [], "body": "ER-модель, нормалізація до 3НФ. " * 20},
            {"number": "3", "title": "Практична реалізація БД",
             "subsections": [], "body": "SQL SQL SQL запит запит форма звіт. " * 5},
        ],
        "conclusions": "Висновки за роботою.",
        "references": ["Джерело 1", "Джерело 2"],
    }


def test_spec_from_dict_ignores_unknown_keys():
    spec = RequirementsSpec.from_dict({"work_kind": "курсова", "bogus": 1, "min_sections": 3})
    assert spec.work_kind == "курсова"
    assert spec.min_sections == 3


def test_compliance_all_pass():
    spec = RequirementsSpec(
        required_sections=["Аналіз предметної області", "Проектування бази даних",
                           "Практична реалізація БД"],
        min_sections=3, max_sections=4,
        required_intro_parts=["актуальність", "мета", "завдання"],
    )
    rep = check_compliance(_doc(), spec)
    assert rep["ok"], rep["checks"]
    assert rep["passed"] == rep["total"]


def test_compliance_detects_missing_section_and_wrong_count():
    doc = _doc()
    doc["sections"] = doc["sections"][:1]  # оставили 1 раздел из требуемых
    spec = RequirementsSpec(
        required_sections=["Аналіз предметної області", "Проектування бази даних"],
        min_sections=3, max_sections=4,
    )
    rep = check_compliance(doc, spec)
    assert not rep["ok"]
    missing = next(c for c in rep["checks"] if c["rule"] == "Розділ «Проектування бази даних»")
    assert not missing["ok"]
    cnt = next(c for c in rep["checks"] if "Кількість розділів" in c["rule"])
    assert not cnt["ok"]


def test_quantitative_and_page_checks_present():
    spec = RequirementsSpec(page_limit=30, quantitative={"SQL-запити": 3})
    rep = check_compliance(_doc(), spec)
    rules = {c["rule"] for c in rep["checks"]}
    assert any("SQL" in r for r in rules)
    assert any("Обсяг" in r for r in rules)


def test_default_formatting_matches_methodichka():
    assert DEFAULT_FORMATTING["font"] == "Times New Roman"
    assert DEFAULT_FORMATTING["size_pt"] == 14
    assert DEFAULT_FORMATTING["line_spacing"] == 1.5
    assert DEFAULT_FORMATTING["margins_cm"]["right"] == 2.5
