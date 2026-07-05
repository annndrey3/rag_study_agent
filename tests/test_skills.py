"""Smoke-тесты реестра скилов и декоратора @skill (чистые)."""

import pytest

from core.skills import Skill, SkillRegistry, skill


def _noop(**kwargs):
    return kwargs


def test_register_get_has_names():
    reg = SkillRegistry()
    s = Skill("a.b", "desc", _noop, category="cat", tier="fast")
    reg.register(s)
    assert reg.has("a.b")
    assert reg.get("a.b") is s
    assert "a.b" in reg.names()


def test_duplicate_register_raises_unless_overwrite():
    reg = SkillRegistry()
    reg.register(Skill("x", "", _noop))
    with pytest.raises(ValueError):
        reg.register(Skill("x", "", _noop))
    reg.register(Skill("x", "", _noop), overwrite=True)  # не должно падать


def test_missing_get_raises():
    with pytest.raises(KeyError):
        SkillRegistry().get("nope")


def test_run_dispatches_kwargs():
    reg = SkillRegistry()
    reg.register(Skill("echo", "", lambda **kw: kw))
    assert reg.run("echo", a=1, b=2) == {"a": 1, "b": 2}


def test_by_category_and_manifest_shape():
    reg = SkillRegistry()
    reg.register(Skill("p.one", "d1", _noop, category="pdf"))
    reg.register(Skill("t.one", "d2", _noop, category="text", tier="fast"))
    cats = reg.by_category()
    assert "pdf" in cats and "text" in cats
    man = reg.manifest()
    assert {m["name"] for m in man} == {"p.one", "t.one"}
    assert all({"name", "description", "category", "tier", "params"} <= set(m) for m in man)


def test_decorator_registers_and_marks_source():
    reg = SkillRegistry()

    @skill("dec.skill", "decorated", tier="quality", registry=reg)
    def _fn(text):
        return text.upper()

    assert reg.has("dec.skill")
    assert reg.get("dec.skill").source == "llm"  # tier задан -> источник llm
    assert reg.run("dec.skill", text="hi") == "HI"
