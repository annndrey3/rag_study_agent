"""
Orchestrator (brain) — «мозг» на базе платформы core.

Планирует цель на естественном языке в последовательность скилов
(`core.orchestrator.Router`) и раздаёт их study-agent'у как job-файлы вида
``{"skill": "...", "args": {...}}``. Исполняет их worker.

Источник цели: переменная GOAL и/или файл workspace/goal.txt.
Также поддерживает готовый workspace/plan.json (список задач напрямую).

HTTP-статус — на порту PORT (по умолчанию 5182).
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List

from core.orchestrator import Router

WORKSPACE = os.getenv("WORKSPACE", "/app/workspace")
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "8"))
PORT = int(os.getenv("PORT", "5182"))
GOAL = os.getenv("GOAL", "").strip()

_router: Router | None = None


def _log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[orchestrator {ts}] {msg}", flush=True)


def router() -> Router:
    global _router
    if _router is None:
        _router = Router(workspace=WORKSPACE)
    return _router


# --------------------------------------------------------------------------- #
def _emit_job(name: str, job: Dict[str, Any]) -> bool:
    job_path = Path(WORKSPACE) / f"{name}.job.json"
    done_path = Path(WORKSPACE) / f"{name}.job.done"
    result_path = Path(WORKSPACE) / f"{name}.result.json"
    if job_path.exists() or done_path.exists() or result_path.exists():
        return False
    job_path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(f"Задача -> worker: {job_path.name} ({job.get('skill') or job.get('operation')})")
    return True


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in text)[:40].strip("_") or "goal"


def plan_goal(goal: str) -> None:
    """Спланировать цель в шаги-скилы и раздать их worker'у."""
    marker = Path(WORKSPACE) / f".planned_{_slug(goal)}"
    if marker.exists():
        return
    steps = router().plan(goal)
    slug = _slug(goal)
    for i, step in enumerate(steps, start=1):
        _emit_job(f"{slug}_step{i}", {"skill": step.skill, "args": step.args})
    marker.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    _log(f"Цель «{goal[:50]}» -> {len(steps)} задач(и)")


def apply_plan_file() -> bool:
    plan_path = Path(WORKSPACE) / "plan.json"
    if not plan_path.exists():
        return False
    try:
        data = json.loads(plan_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        _log(f"Некорректный plan.json: {exc}")
        return False
    jobs = data.get("jobs", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for i, job in enumerate(jobs, start=1):
        _emit_job(job.get("name", f"plan{i}"), job)
    plan_path.rename(plan_path.with_suffix(".applied.json"))
    return True


def tick() -> None:
    apply_plan_file()
    goal = GOAL
    goal_file = Path(WORKSPACE) / "goal.txt"
    if not goal and goal_file.exists():
        goal = goal_file.read_text(encoding="utf-8").strip()
    if goal:
        plan_goal(goal)


# --------------------------------------------------------------------------- #
def _snapshot() -> Dict[str, Any]:
    ws = Path(WORKSPACE)
    files = sorted(p.name for p in ws.iterdir() if p.is_file()) if ws.exists() else []
    results = []
    for rp in sorted(ws.glob("*.result.json")):
        try:
            results.append(json.loads(rp.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass
    return {
        "service": "orchestrator",
        "goal": GOAL,
        "skills": router().registry.names(),
        "llm": router().gateway.health(),
        "workspace_files": files,
        "results": results[-20:],
        "time": datetime.now(timezone.utc).isoformat(),
    }


class _StatusHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = json.dumps(_snapshot(), ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def _serve_status() -> None:
    try:
        HTTPServer(("0.0.0.0", PORT), _StatusHandler).serve_forever()
    except Exception as exc:  # noqa: BLE001
        _log(f"HTTP-статус не запущен: {exc}")


def main() -> None:
    Path(WORKSPACE).mkdir(parents=True, exist_ok=True)
    threading.Thread(target=_serve_status, daemon=True).start()
    _log(f"Orchestrator (core) запущен. workspace={WORKSPACE} port={PORT} "
         f"goal={'set' if GOAL else 'none'}")
    while True:
        try:
            tick()
        except Exception as exc:  # noqa: BLE001
            _log(f"Ошибка планирования: {exc}")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
