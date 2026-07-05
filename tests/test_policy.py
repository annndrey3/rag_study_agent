"""Smoke-тесты политики маршрутизации LLM (чистые, без сети/зависимостей)."""

import pytest

from core.policy import Provider, default_policy


def test_all_tiers_present_with_candidates():
    pol = default_policy()
    for tier in ("fast", "quality", "long", "embed"):
        assert tier in pol.tiers
        assert pol.tiers[tier], f"тир {tier} без кандидатов"


def test_routing_by_task_type():
    pol = default_policy()
    # fast -> локальная Ollama первой; quality -> облако первым
    assert pol.tiers["fast"][0].name == "ollama"
    assert pol.tiers["quality"][0].name == "openai"


def test_openai_available_only_with_key(monkeypatch):
    p = Provider("openai", "gpt-4o", "https://api.openai.com/v1", "")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert p.available is False
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert p.available is True


def test_candidates_filter_unavailable_and_fallback(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    pol = default_policy()
    cands = pol.candidates("quality")  # openai недоступен -> остаётся ollama-fallback
    assert cands, "должен остаться хотя бы локальный fallback"
    assert all(c.available for c in cands)
    assert cands[0].name == "ollama"


def test_unknown_tier_raises():
    with pytest.raises(KeyError):
        default_policy().candidates("does-not-exist")


def test_review_tier_prefers_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-test")
    pol = default_policy()
    assert "review" in pol.tiers
    assert pol.candidates("review")[0].name == "gemini"


def test_gemini_available_only_with_key(monkeypatch):
    p = Provider("gemini", "gemini-2.0-flash", "https://x/", "")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert p.available is False
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert p.available is True
