"""
Реестр скилов — основа масштабируемой «сети скилов».

Скил — самодостаточная способность: имя, описание, обработчик, категория и
(для LLM-скилов) тир модели. Скилы бывают:

  * детерминированные (tier=None) — напр. обёртки над processor-операциями;
  * LLM-скилы (tier="fast"/"quality"/...) — используют LLM-шлюз.

Реестр позволяет находить, перечислять и вызывать скилы, а также отдавать
их манифест планировщику (какие способности доступны под цель).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


@dataclass
class Skill:
    name: str
    description: str
    handler: Callable[..., Any]
    category: str = "general"
    tier: Optional[str] = None          # None -> детерминированный скил
    params: Dict[str, str] = field(default_factory=dict)  # имя -> подсказка
    source: str = "custom"              # "processor" | "llm" | "custom"

    def run(self, **kwargs) -> Any:
        return self.handler(**kwargs)

    def manifest(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "tier": self.tier,
            "params": self.params,
        }


class SkillRegistry:
    def __init__(self) -> None:
        self._skills: Dict[str, Skill] = {}

    def register(self, skill: Skill, *, overwrite: bool = False) -> Skill:
        if skill.name in self._skills and not overwrite:
            raise ValueError(f"Скил '{skill.name}' уже зарегистрирован")
        self._skills[skill.name] = skill
        return skill

    def get(self, name: str) -> Skill:
        if name not in self._skills:
            raise KeyError(f"Скил '{name}' не найден")
        return self._skills[name]

    def has(self, name: str) -> bool:
        return name in self._skills

    def names(self) -> List[str]:
        return sorted(self._skills)

    def list(self) -> List[Skill]:
        return [self._skills[n] for n in self.names()]

    def by_category(self) -> Dict[str, List[str]]:
        out: Dict[str, List[str]] = {}
        for s in self.list():
            out.setdefault(s.category, []).append(s.name)
        return out

    def manifest(self) -> List[Dict[str, Any]]:
        """Компактный список для передачи планировщику/LLM."""
        return [s.manifest() for s in self.list()]

    def run(self, name: str, **kwargs) -> Any:
        return self.get(name).run(**kwargs)


# Глобальный реестр по умолчанию + декоратор-регистратор.
default_registry = SkillRegistry()


def skill(
    name: str,
    description: str = "",
    *,
    category: str = "general",
    tier: Optional[str] = None,
    params: Optional[Dict[str, str]] = None,
    registry: Optional[SkillRegistry] = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    Декоратор: зарегистрировать функцию как скил.

    Пример::

        @skill("text.summarize", "Кратко пересказать текст", tier="fast")
        def summarize(text: str, gateway) -> str: ...
    """
    target = registry or default_registry

    def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
        target.register(Skill(
            name=name,
            description=description or (fn.__doc__ or "").strip(),
            handler=fn,
            category=category,
            tier=tier,
            params=params or {},
            source="llm" if tier else "custom",
        ))
        return fn

    return deco
