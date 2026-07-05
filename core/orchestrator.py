"""
Роутер/планировщик — превращает цель на естественном языке в план из скилов
и исполняет его.

Два планировщика:
  * LLM-планировщик — отдаёт цель + манифест скилов модели (тир "quality"),
    получает JSON-план вида [{"skill": "...", "args": {...}}].
  * Оффлайн-планировщик — эвристика на случай отсутствия LLM: конвертирует
    документы из рабочей папки.

Исполнитель прогоняет шаги последовательно через реестр и собирает результаты.
"""

from __future__ import annotations

import inspect
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .llm import LLMGateway, LLMUnavailableError
from .registry import build_registry
from .skills import SkillRegistry

DOC_EXT = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".html", ".htm", ".epub", ".csv"}


@dataclass
class PlanStep:
    skill: str
    args: Dict[str, Any] = field(default_factory=dict)


@dataclass
class StepResult:
    skill: str
    ok: bool
    output: Any = None
    error: Optional[str] = None


class Router:
    def __init__(
        self,
        registry: Optional[SkillRegistry] = None,
        gateway: Optional[LLMGateway] = None,
        workspace: str = ".",
    ) -> None:
        self.gateway = gateway or LLMGateway()
        self.registry = registry or build_registry(self.gateway)
        self.workspace = workspace

    # ------------------------------------------------------------------ #
    # Планирование
    # ------------------------------------------------------------------ #
    def plan(self, goal: str) -> List[PlanStep]:
        """Спланировать шаги под цель: LLM, с откатом на эвристику."""
        try:
            return self._plan_llm(goal)
        except LLMUnavailableError as exc:
            print(f"[router] LLM недоступен ({exc}); оффлайн-режим")
            return self._plan_offline(goal)
        except Exception as exc:  # noqa: BLE001 — баг планировщика не должен ронять прогон
            print(f"[router] ошибка LLM-планировщика ({exc!r}); оффлайн-режим")
            return self._plan_offline(goal)

    def _plan_llm(self, goal: str) -> List[PlanStep]:
        manifest = [
            {"name": s["name"], "description": s["description"], "params": s["params"]}
            for s in self.registry.manifest()
        ]
        files = self._workspace_files()
        prompt = (
            f"Цель пользователя: {goal}\n\n"
            f"Файлы в рабочей папке: {files}\n\n"
            f"Доступные скилы:\n{json.dumps(manifest, ensure_ascii=False)}\n\n"
            "Составь минимальный план как JSON-массив шагов вида "
            '[{"skill":"<имя>","args":{...}}]. '
            "Используй только перечисленные скилы. Верни ТОЛЬКО JSON."
        )
        raw = self.gateway.chat(
            prompt,
            system="Ты планировщик задач. Отвечаешь строго JSON-массивом шагов.",
            tier="quality",
        )
        return self._parse_plan(raw)

    @staticmethod
    def _parse_plan(raw: str) -> List[PlanStep]:
        start, end = raw.find("["), raw.rfind("]")
        if start < 0 or end < 0:
            raise ValueError(f"В ответе нет JSON-массива: {raw[:200]}")
        data = json.loads(raw[start:end + 1])
        return [PlanStep(skill=s["skill"], args=s.get("args", {})) for s in data]

    def _plan_offline(self, goal: str) -> List[PlanStep]:
        """Эвристика: сконвертировать все документы из рабочей папки."""
        steps: List[PlanStep] = []
        for name in self._workspace_files():
            if Path(name).suffix.lower() in DOC_EXT:
                steps.append(PlanStep(
                    skill="convert",
                    args={"inputs": [name], "output": f"{Path(name).stem}.md"},
                ))
        return steps

    # ------------------------------------------------------------------ #
    # Исполнение
    # ------------------------------------------------------------------ #
    def execute(self, plan: List[PlanStep]) -> List[StepResult]:
        results: List[StepResult] = []
        for step in plan:
            if not self.registry.has(step.skill):
                results.append(StepResult(step.skill, False, error="скил не найден"))
                continue
            handler = self.registry.get(step.skill).handler
            args = self._prepare_args(handler, step.args)
            try:
                out = self.registry.run(step.skill, **args)
                results.append(StepResult(step.skill, True, output=out))
            except Exception as exc:  # noqa: BLE001
                results.append(StepResult(step.skill, False, error=str(exc)))
        return results

    def _prepare_args(self, handler, raw_args: Dict[str, Any]) -> Dict[str, Any]:
        """Подготовить аргументы шага перед вызовом обработчика.

        Отбрасываем ключи, которых обработчик не принимает (защита от
        галлюцинаций LLM-плана — иначе вызов упадёт с TypeError), и
        подставляем workspace любому скилу, который его принимает.
        """
        args = dict(raw_args)
        try:
            params = inspect.signature(handler).parameters
        except (TypeError, ValueError):
            return args  # сигнатуру не прочитать — передаём как есть
        accepts_kwargs = any(p.kind is p.VAR_KEYWORD for p in params.values())
        if not accepts_kwargs:
            for key in [k for k in args if k not in params]:
                args.pop(key)
        if "workspace" in params:
            args.setdefault("workspace", self.workspace)
        return args

    def run(self, goal: str) -> Dict[str, Any]:
        plan = self.plan(goal)
        results = self.execute(plan)
        return {
            "goal": goal,
            "plan": [{"skill": s.skill, "args": s.args} for s in plan],
            "results": [
                {"skill": r.skill, "ok": r.ok, "output": r.output, "error": r.error}
                for r in results
            ],
        }

    # ------------------------------------------------------------------ #
    def _workspace_files(self) -> List[str]:
        ws = Path(self.workspace)
        if not ws.exists():
            return []
        return sorted(p.name for p in ws.iterdir() if p.is_file())
