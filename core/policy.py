"""
Политика моделей — маршрутизация «по типу задачи».

Каждый скил объявляет *тир* (например, "fast", "quality", "embed"), а политика
переводит тир в упорядоченный список кандидатов-провайдеров. Первый доступный
кандидат используется, остальные — fallback.

И локальные модели (Ollama), и OpenAI работают через один OpenAI-совместимый
клиент — различается только base_url и ключ.

Всё переопределяется переменными окружения, поэтому в Docker/локально ничего
не хардкодится.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class Provider:
    """Один провайдер-кандидат для тира."""
    name: str            # человекочитаемое имя, напр. "ollama" / "openai"
    model: str           # имя модели
    base_url: str        # OpenAI-совместимый эндпоинт
    api_key: str         # ключ (для локальных — любой непустой)
    kind: str = "chat"   # "chat" | "embed"

    @property
    def available(self) -> bool:
        """Облачный кандидат доступен только при заданном ключе."""
        if self.name == "openai":
            return bool(os.getenv("OPENAI_API_KEY"))
        if self.name == "gemini":
            return bool(os.getenv("GEMINI_API_KEY"))
        return True  # локальные считаем доступными (проверка — при вызове)


def _ollama_base() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")


def _openai_base() -> str:
    return os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")


def _openai_key() -> str:
    return os.getenv("OPENAI_API_KEY", "")


def _ollama(model: str, kind: str = "chat") -> Provider:
    return Provider("ollama", model, _ollama_base(), "ollama", kind)


def _openai(model: str, kind: str = "chat") -> Provider:
    return Provider("openai", model, _openai_base(), _openai_key(), kind)


def _gemini_base() -> str:
    # OpenAI-совместимый эндпоинт Google Gemini.
    return os.getenv(
        "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
    )


def _gemini_key() -> str:
    return os.getenv("GEMINI_API_KEY", "")


def _gemini(model: str, kind: str = "chat") -> Provider:
    return Provider("gemini", model, _gemini_base(), _gemini_key(), kind)


@dataclass
class Policy:
    """Тир -> упорядоченные кандидаты (primary, затем fallback)."""
    tiers: Dict[str, List[Provider]] = field(default_factory=dict)

    def candidates(self, tier: str) -> List[Provider]:
        providers = self.tiers.get(tier)
        if not providers:
            raise KeyError(
                f"Неизвестный тир '{tier}'. Доступно: {', '.join(self.tiers)}"
            )
        return [p for p in providers if p.available]


def default_policy() -> Policy:
    """
    Политика по умолчанию (маршрутизация по типу задачи):

      fast     — быстрое/объёмное/черновое  -> локальная Ollama (+ OpenAI fallback)
      quality  — сложное рассуждение/финал   -> OpenAI (+ локальная fallback)
      long     — большой контекст            -> OpenAI (+ локальная fallback)
      embed    — эмбеддинги (мультиязычные)  -> локальная bge-m3 (+ OpenAI fallback)
      review   — рецензирование/контроль     -> Gemini (+ OpenAI/локальная fallback)

    Модели переопределяются переменными LLM_FAST_MODEL / LLM_QUALITY_MODEL /
    LLM_EMBED_MODEL / LLM_REVIEW_MODEL и т.п.
    """
    # По умолчанию — украиноспособные локальные модели (см. .env.example).
    fast_model = os.getenv("LLM_FAST_MODEL", "gemma2:2b")
    quality_model = os.getenv("LLM_QUALITY_MODEL", "gpt-4o")
    long_model = os.getenv("LLM_LONG_MODEL", quality_model)
    embed_local = os.getenv("LLM_EMBED_MODEL", "bge-m3")
    embed_cloud = os.getenv("LLM_EMBED_CLOUD_MODEL", "text-embedding-3-small")
    local_quality = os.getenv("LLM_LOCAL_QUALITY_MODEL", fast_model)
    review_model = os.getenv("LLM_REVIEW_MODEL", "gemini-2.0-flash")

    return Policy(tiers={
        "fast":    [_ollama(fast_model),        _openai(quality_model)],
        "quality": [_openai(quality_model),     _ollama(local_quality)],
        "long":    [_openai(long_model),        _ollama(local_quality)],
        "embed":   [_ollama(embed_local, "embed"), _openai(embed_cloud, "embed")],
        # Рецензент: Gemini основной, с откатом на OpenAI и локаль.
        "review":  [_gemini(review_model), _openai(quality_model), _ollama(local_quality)],
    })


_DEFAULT: Optional[Policy] = None


def get_policy() -> Policy:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = default_policy()
    return _DEFAULT


def resolve_tier(tier: str) -> List[Provider]:
    """Вернуть доступных кандидатов для тира (по умолчанию политика)."""
    return get_policy().candidates(tier)
