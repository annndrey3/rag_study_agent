"""
LLM-шлюз — единая точка обращения к моделям.

И Ollama (локально), и OpenAI (облако) говорят по протоколу OpenAI Chat
Completions, поэтому используется один клиент (пакет ``openai``) с разными
base_url/ключом. Маршрутизация — по *тиру* задачи через :mod:`core.policy`,
с автоматическим fallback на следующего кандидата при ошибке.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from .policy import Policy, Provider, get_policy


class LLMUnavailableError(RuntimeError):
    """Ни один кандидат тира не смог обслужить запрос."""


class LLMGateway:
    def __init__(self, policy: Optional[Policy] = None):
        self.policy = policy or get_policy()
        self._clients: Dict[str, Any] = {}  # кэш клиентов по (base_url|key)

    # ------------------------------------------------------------------ #
    def _client(self, provider: Provider):
        from openai import OpenAI  # ленивый импорт

        cache_key = f"{provider.base_url}|{provider.api_key}"
        if cache_key not in self._clients:
            self._clients[cache_key] = OpenAI(
                base_url=provider.base_url,
                api_key=provider.api_key or "not-needed",
            )
        return self._clients[cache_key]

    # ------------------------------------------------------------------ #
    def complete(
        self,
        messages: Sequence[Dict[str, str]],
        *,
        tier: str = "fast",
        temperature: float = 0.3,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> str:
        """
        Выполнить chat-запрос по тиру. Возвращает текст ответа.

        Перебирает кандидатов тира; при ошибке провайдера пробует следующего.
        """
        candidates = self.policy.candidates(tier)
        if not candidates:
            raise LLMUnavailableError(
                f"Для тира '{tier}' нет доступных провайдеров "
                f"(проверь OLLAMA_BASE_URL / OPENAI_API_KEY)"
            )

        errors = []
        for provider in candidates:
            try:
                resp = self._client(provider).chat.completions.create(
                    model=provider.model,
                    messages=list(messages),
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **kwargs,
                )
                return resp.choices[0].message.content or ""
            except Exception as exc:  # noqa: BLE001 — fallback на следующего
                errors.append(f"{provider.name}/{provider.model}: {exc}")
                continue

        raise LLMUnavailableError(
            f"Тир '{tier}': все провайдеры недоступны:\n  " + "\n  ".join(errors)
        )

    def chat(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        tier: str = "fast",
        **kwargs,
    ) -> str:
        """Упрощённый вызов: строка -> строка."""
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return self.complete(messages, tier=tier, **kwargs)

    # ------------------------------------------------------------------ #
    def embed(self, texts: Sequence[str], *, tier: str = "embed") -> List[List[float]]:
        """Получить эмбеддинги для списка строк (для RAG)."""
        candidates = self.policy.candidates(tier)
        if not candidates:
            raise LLMUnavailableError(f"Для тира '{tier}' нет доступных провайдеров")

        errors = []
        for provider in candidates:
            try:
                resp = self._client(provider).embeddings.create(
                    model=provider.model, input=list(texts)
                )
                return [item.embedding for item in resp.data]
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{provider.name}/{provider.model}: {exc}")
                continue

        raise LLMUnavailableError(
            f"Тир '{tier}': эмбеддинги недоступны:\n  " + "\n  ".join(errors)
        )

    # ------------------------------------------------------------------ #
    def health(self) -> Dict[str, Any]:
        """Какие тиры/провайдеры сконфигурированы (без реальных вызовов)."""
        out: Dict[str, Any] = {}
        for tier in self.policy.tiers:
            out[tier] = [
                {"provider": p.name, "model": p.model, "available": p.available}
                for p in self.policy.tiers[tier]
            ]
        return out
