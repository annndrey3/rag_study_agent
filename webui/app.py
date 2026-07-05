"""
Веб-панель управления платформой «сеть скилов».

FastAPI-бэкенд, использующий core+processor напрямую. Даёт:
  * мониторинг всех сервисов, LLM-шлюза и Qdrant;
  * управление файлами рабочей папки (загрузка/скачивание/удаление);
  * запуск любого из скилов реестра (синхронно или фоновой задачей);
  * управление векторной БД (коллекции, ингестия, поиск, RAG-ответ);
  * конвейер академических работ;
  * просмотр очереди задач и результатов.

Статика SPA монтируется в корень, API — под /api.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.llm import LLMGateway
from core.registry import build_registry
from core.rag import RagService
from core.academic import AcademicWriter

WORKSPACE = os.getenv("WORKSPACE", "/app/workspace")
QDRANT_URL = os.getenv("QDRANT_URL", "http://qdrant:6333")
Path(WORKSPACE).mkdir(parents=True, exist_ok=True)

# --- Инициализация ядра (единожды) ---
gateway = LLMGateway()
rag = RagService(gateway)
registry = build_registry(gateway)
writer = AcademicWriter(gateway, rag)

app = FastAPI(title="PDF EDITOR — Control Panel", version="1.0")

# --- Фоновые задачи ---
TASKS: Dict[str, Dict[str, Any]] = {}
_task_lock = threading.Lock()


def _now() -> float:
    return time.time()


def _run_task(task_id: str, fn) -> None:
    try:
        result = fn()
        with _task_lock:
            TASKS[task_id].update(status="done", result=result, finished=_now())
    except Exception as exc:  # noqa: BLE001
        with _task_lock:
            TASKS[task_id].update(status="error", error=str(exc), finished=_now())


def _spawn(kind: str, label: str, fn) -> str:
    task_id = uuid.uuid4().hex[:12]
    with _task_lock:
        TASKS[task_id] = {"id": task_id, "kind": kind, "label": label,
                          "status": "running", "started": _now(),
                          "result": None, "error": None, "finished": None}
    threading.Thread(target=_run_task, args=(task_id, fn), daemon=True).start()
    return task_id


# ═══════════════════════════════ Мониторинг ═══════════════════════════════ #
def _ping(url: str, timeout: float = 2.0) -> Dict[str, Any]:
    t0 = _now()
    try:
        r = requests.get(url, timeout=timeout)
        return {"up": True, "code": r.status_code, "ms": round((_now() - t0) * 1000)}
    except Exception as exc:  # noqa: BLE001
        return {"up": False, "code": None, "ms": None, "error": str(exc)[:80]}


@app.get("/api/system")
def system() -> Dict[str, Any]:
    ollama_root = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434/v1").rstrip("/")
    if ollama_root.endswith("/v1"):
        ollama_root = ollama_root[:-3]
    ollama_tags = ollama_root + "/api/tags"
    services = {
        "study-agent": _ping(os.getenv("WORKER_PING", "http://study-agent:5181/")),
        "orchestrator": _ping(os.getenv("ORCH_PING", "http://orchestrator:5182/")),
        "qdrant": _ping(QDRANT_URL + "/readyz"),
        "ollama": _ping(ollama_tags),
    }
    # Модели Ollama (если доступна)
    models: List[str] = []
    try:
        r = requests.get(ollama_tags, timeout=2)
        models = [m["name"] for m in r.json().get("models", [])]
    except Exception:  # noqa: BLE001
        pass

    files = [p for p in Path(WORKSPACE).iterdir() if p.is_file()] if Path(WORKSPACE).exists() else []
    return {
        "services": services,
        "llm": gateway.health(),
        "ollama_models": models,
        "skills_count": len(registry.names()),
        "workspace_files": len(files),
        "collections": _collections(),
        "time": _now(),
    }


# ═══════════════════════════════ Скилы ════════════════════════════════════ #
@app.get("/api/skills")
def skills() -> List[Dict[str, Any]]:
    return registry.manifest()


class RunReq(BaseModel):
    args: Dict[str, Any] = {}
    background: bool = False


@app.post("/api/skills/{name}/run")
def run_skill(name: str, req: RunReq) -> Dict[str, Any]:
    if not registry.has(name):
        raise HTTPException(404, f"Скил '{name}' не найден")
    args = dict(req.args)
    import inspect
    handler = registry.get(name).handler
    try:
        if "workspace" in inspect.signature(handler).parameters:
            args.setdefault("workspace", WORKSPACE)
    except (TypeError, ValueError):
        pass

    if req.background:
        tid = _spawn("skill", name, lambda: registry.run(name, **args))
        return {"task_id": tid}
    try:
        return {"ok": True, "output": registry.run(name, **args)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


# ═══════════════════════════════ Файлы ════════════════════════════════════ #
@app.get("/api/files")
def list_files() -> List[Dict[str, Any]]:
    ws = Path(WORKSPACE)
    if not ws.exists():
        return []
    out = []
    for p in sorted(ws.iterdir()):
        if p.is_file():
            out.append({"name": p.name, "size": p.stat().st_size,
                        "ext": p.suffix.lower().lstrip(".")})
    return out


@app.post("/api/files")
async def upload_file(file: UploadFile = File(...)) -> Dict[str, Any]:
    dest = Path(WORKSPACE) / Path(file.filename).name
    dest.write_bytes(await file.read())
    return {"ok": True, "name": dest.name, "size": dest.stat().st_size}


@app.get("/api/files/{name}")
def download_file(name: str):
    p = Path(WORKSPACE) / Path(name).name
    if not p.exists():
        raise HTTPException(404, "Файл не найден")
    return FileResponse(str(p), filename=p.name)


@app.delete("/api/files/{name}")
def delete_file(name: str) -> Dict[str, Any]:
    p = Path(WORKSPACE) / Path(name).name
    if p.exists():
        p.unlink()
    return {"ok": True}


# ═══════════════════════════════ RAG / БД ═════════════════════════════════ #
def _qdrant():
    from qdrant_client import QdrantClient
    return QdrantClient(url=QDRANT_URL)


def _collections() -> List[Dict[str, Any]]:
    try:
        client = _qdrant()
        out = []
        for c in client.get_collections().collections:
            try:
                cnt = client.count(c.name).count
            except Exception:  # noqa: BLE001
                cnt = None
            out.append({"name": c.name, "points": cnt})
        return out
    except Exception:  # noqa: BLE001
        return []


@app.get("/api/rag/collections")
def rag_collections() -> List[Dict[str, Any]]:
    result = _collections()
    for c in result:
        try:
            c["sources"] = rag.store(c["name"]).list_sources()
        except Exception:  # noqa: BLE001
            c["sources"] = []
    return result


class IngestReq(BaseModel):
    path: str
    collection: str = "default"


@app.post("/api/rag/ingest")
def rag_ingest(req: IngestReq) -> Dict[str, Any]:
    tid = _spawn("ingest", f"{req.path} → {req.collection}",
                 lambda: rag.ingest_file(req.path, collection=req.collection, workspace=WORKSPACE))
    return {"task_id": tid}


class SearchReq(BaseModel):
    query: str
    collection: str = "default"
    top_k: int = 5


@app.post("/api/rag/search")
def rag_search(req: SearchReq) -> Dict[str, Any]:
    try:
        return {"ok": True, "hits": rag.search(req.query, collection=req.collection, top_k=req.top_k)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


@app.post("/api/rag/query")
def rag_query(req: SearchReq) -> Dict[str, Any]:
    tid = _spawn("rag.query", req.query,
                 lambda: rag.answer(req.query, collection=req.collection, top_k=req.top_k))
    return {"task_id": tid}


@app.delete("/api/rag/collections/{name}")
def rag_drop(name: str) -> Dict[str, Any]:
    try:
        rag.store(name).reset()
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


# ═══════════════════════════════ Академика ════════════════════════════════ #
class AcademicReq(BaseModel):
    topic: str
    work_type: str = "курсова"
    sources: Optional[str] = None
    collection: str = "coursework"
    meta: Dict[str, Any] = {}
    formats: List[str] = ["md", "docx", "pdf"]
    methodology: Optional[str] = None  # файл методички -> строгие правила
    review: bool = False               # рецензия Gemini + доработка
    max_revisions: int = 1


@app.post("/api/academic/write")
def academic_write(req: AcademicReq) -> Dict[str, Any]:
    tid = _spawn("academic.write", req.topic, lambda: writer.write(
        req.topic, work_type=req.work_type, sources=req.sources,
        collection=req.collection, workspace=WORKSPACE, meta=req.meta,
        formats=req.formats, out_dir=WORKSPACE, methodology=req.methodology,
        review=req.review, max_revisions=req.max_revisions,
    ))
    return {"task_id": tid}


class MethodologyReq(BaseModel):
    path: str  # файл методички в рабочей папке


@app.post("/api/academic/methodology")
def academic_methodology(req: MethodologyReq) -> Dict[str, Any]:
    """Извлечь правила из методички и вернуть — «как модель поняла требования»."""
    tid = _spawn("academic.methodology", req.path,
                 lambda: registry.run("academic.methodology", path=req.path, workspace=WORKSPACE))
    return {"task_id": tid}


class ReviewReq(BaseModel):
    topic: str
    part: str
    text: str
    min_score: int = 70


@app.post("/api/academic/review")
def academic_review(req: ReviewReq) -> Dict[str, Any]:
    """Рецензия части работы моделью-контролёром (Gemini, тир review)."""
    tid = _spawn("academic.review", req.part, lambda: registry.run(
        "academic.review", topic=req.topic, part=req.part, text=req.text,
        min_score=req.min_score))
    return {"task_id": tid}


# ═══════════════════════════════ Задачи ═══════════════════════════════════ #
@app.get("/api/tasks")
def list_tasks() -> List[Dict[str, Any]]:
    with _task_lock:
        return sorted(TASKS.values(), key=lambda t: t["started"], reverse=True)[:50]


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str) -> Dict[str, Any]:
    with _task_lock:
        if task_id not in TASKS:
            raise HTTPException(404, "Задача не найдена")
        return TASKS[task_id]


@app.get("/api/jobs")
def jobs() -> Dict[str, Any]:
    ws = Path(WORKSPACE)
    if not ws.exists():
        return {"pending": [], "done": [], "results": []}
    results = []
    for rp in sorted(ws.glob("*.result.json")):
        try:
            import json
            results.append(json.loads(rp.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass
    return {
        "pending": sorted(p.name for p in ws.glob("*.job.json")),
        "done": sorted(p.name for p in ws.glob("*.job.done")),
        "results": results[-30:],
    }


# ═══════════════════════════════ LLM тест ═════════════════════════════════ #
class ChatReq(BaseModel):
    prompt: str
    tier: str = "fast"


@app.post("/api/llm/chat")
def llm_chat(req: ChatReq) -> Dict[str, Any]:
    tid = _spawn("llm.chat", req.prompt[:40],
                 lambda: gateway.chat(req.prompt, tier=req.tier))
    return {"task_id": tid}


# --- Статика SPA (в самом конце, чтобы не перехватывать /api) ---
_STATIC = Path(__file__).parent / "static"
app.mount("/", StaticFiles(directory=str(_STATIC), html=True), name="static")
