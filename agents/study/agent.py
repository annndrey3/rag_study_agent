"""
Study Agent — воркер многофункционального обработчика файлов.

Два режима работы над общей папкой (shared_workspace):

1. Очередь задач. Кладёшь ``<name>.job.json`` (см. processor.jobs) — воркер
   выполняет операцию и пишет отчёт ``<name>.result.json``, а сам файл
   задачи переименовывает в ``<name>.job.done``.

2. Авто-конвертация. Любой документ (PDF/DOCX/XLSX/PPTX/HTML/EPUB/картинка),
   у которого ещё нет спутника ``.md``, автоматически конвертируется в
   Markdown через MarkItDown. Отключается ``AUTO_CONVERT=0``.

Запуск::

    python agent.py            # бесконечный цикл (Docker)
    python agent.py once       # один проход и выход (для тестов)
"""

from __future__ import annotations

import inspect
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from processor import dispatch, JobSpec, OPERATIONS

# Реестр скилов платформы core (RAG, академписьмо, LLM). Подгружается лениво;
# если core/зависимости недоступны — воркер обрабатывает только processor-задачи.
_registry = None
_registry_tried = False


def _get_registry():
    global _registry, _registry_tried
    if _registry_tried:
        return _registry
    _registry_tried = True
    try:
        try:
            from core.registry import build_registry
        except ImportError:
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # корень репо
            from core.registry import build_registry
        _registry = build_registry()
        _log(f"core-реестр загружен: {len(_registry.names())} скилов")
    except Exception as exc:  # noqa: BLE001
        _log(f"core недоступен ({exc}); только processor-задачи")
        _registry = None
    return _registry


def _run_skill(skill: str, args: dict, workspace: str) -> dict:
    reg = _get_registry()
    if reg is None or not reg.has(skill):
        return {"ok": False, "skill": skill, "error": f"скил '{skill}' недоступен"}
    call_args = dict(args)
    handler = reg.get(skill).handler
    try:
        if "workspace" in inspect.signature(handler).parameters:
            call_args.setdefault("workspace", workspace)
    except (TypeError, ValueError):
        pass
    try:
        out = reg.run(skill, **call_args)
        return {"ok": True, "skill": skill, "output": out}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "skill": skill, "error": str(exc)}

WORKSPACE = os.getenv("WORKSPACE", "/app/workspace")
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "5"))
PORT = int(os.getenv("PORT", "5181"))
AUTO_CONVERT = os.getenv("AUTO_CONVERT", "1").strip().lower() in ("1", "true", "yes")

# Форматы, которые авто-конвертируем в Markdown.
CONVERTIBLE = {
    ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx",
    ".html", ".htm", ".epub", ".csv", ".json", ".xml",
    ".png", ".jpg", ".jpeg", ".msg",
}


def _log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[study {ts}] {msg}", flush=True)


def _write_result(base_path: Path, result_dict: dict) -> None:
    base_path.write_text(
        json.dumps(result_dict, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def process_jobs(workspace: str) -> int:
    """Обработать все *.job.json. Вернуть число выполненных задач."""
    done = 0
    for job_path in sorted(Path(workspace).glob("*.job.json")):
        _log(f"Задача: {job_path.name}")
        try:
            data = json.loads(job_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            _log(f"  -> ОШИБКА чтения: {exc}")
            continue

        if data.get("skill"):
            # Job формата {skill, args} -> через реестр core.
            result = _run_skill(data["skill"], data.get("args", {}), workspace)
            ok = result["ok"]
            summary = result.get("output") if ok else result.get("error")
        else:
            # Legacy {operation, inputs, output, params} -> processor.
            r = dispatch(JobSpec.from_dict(data, workspace=workspace))
            result = {"ok": r.ok, **r.to_dict()}
            ok = r.ok
            summary = r.outputs if ok else r.error

        result_path = job_path.with_suffix("").with_suffix(".result.json")
        _write_result(result_path, {
            "job": job_path.name,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            **result,
        })
        job_path.rename(job_path.with_suffix(".done"))
        _log(f"  -> {'OK' if ok else 'ОШИБКА'}  {summary}")
        done += 1
    return done


def _is_control_file(name: str) -> bool:
    """Служебные файлы конвейера, которые не надо авто-конвертировать."""
    return (
        name.endswith((".job.json", ".result.json", ".job.done"))
        or name in ("plan.json", "plan.applied.json")
    )


def auto_convert(workspace: str) -> int:
    """Авто-конвертация новых документов в Markdown. Вернуть число обработанных."""
    done = 0
    for path in sorted(Path(workspace).iterdir()):
        if not path.is_file():
            continue
        if _is_control_file(path.name):
            continue
        if path.suffix.lower() not in CONVERTIBLE:
            continue
        md_path = path.with_suffix(path.suffix + ".md")
        if md_path.exists():
            continue  # уже конвертировали
        _log(f"Авто-конвертация: {path.name}")
        result = dispatch(JobSpec(
            operation="convert",
            inputs=[path.name],
            output=md_path.name,
            workspace=workspace,
        ))
        status = "OK" if result.ok else f"ОШИБКА: {result.error}"
        _log(f"  -> {status}  {result.outputs or ''}")
        done += 1
    return done


def tick(workspace: str) -> int:
    handled = process_jobs(workspace)
    if AUTO_CONVERT:
        handled += auto_convert(workspace)
    return handled


# --------------------------------------------------------------------------- #
# HTTP-статус (порт 5181)
# --------------------------------------------------------------------------- #
def _snapshot() -> dict:
    ws = Path(WORKSPACE)
    files = sorted(p.name for p in ws.iterdir() if p.is_file()) if ws.exists() else []
    results = []
    for rp in sorted(ws.glob("*.result.json")):
        try:
            results.append(json.loads(rp.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass
    return {
        "service": "study-agent",
        "auto_convert": AUTO_CONVERT,
        "operations": sorted(OPERATIONS),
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
    once = len(sys.argv) > 1 and sys.argv[1] == "once"

    if not once:
        threading.Thread(target=_serve_status, daemon=True).start()

    _log(f"Study Agent запущен. workspace={WORKSPACE} port={PORT} "
         f"auto_convert={AUTO_CONVERT} once={once}")

    if once:
        tick(WORKSPACE)
        return

    while True:
        try:
            tick(WORKSPACE)
        except Exception as exc:  # noqa: BLE001 — воркер не должен падать
            _log(f"Непредвиденная ошибка цикла: {exc}")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
