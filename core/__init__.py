"""
core — платформенный слой «сети скилов».

Компоненты:
  * policy  — политика моделей: тир задачи -> провайдер/модель (Ollama/OpenAI).
  * llm     — единый LLM-шлюз (OpenAI-совместимый) с маршрутизацией и fallback.
  * skills  — реестр скилов (Skill/SkillRegistry) и декоратор @skill.
  * registry— сборка реестра по умолчанию (processor-операции + LLM-скилы).
  * orchestrator — роутер/планировщик: цель -> план из скилов -> исполнение.
"""

from .skills import Skill, SkillRegistry, skill
from .llm import LLMGateway
from .policy import Policy, resolve_tier

__all__ = [
    "Skill",
    "SkillRegistry",
    "skill",
    "LLMGateway",
    "Policy",
    "resolve_tier",
]
