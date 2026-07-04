"""
Конвертация любого документа в Markdown/текст.

Основной путь — локальная библиотека MarkItDown (быстро, надёжно).
Опциональный путь — MCP-сервер MarkItDown ("глаза" системы) по
streamable-HTTP; включается переменной окружения ``USE_MCP=1``.
Если MCP недоступен — автоматический откат на локальный движок.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional


def _local_to_markdown(path: str) -> str:
    """Конвертация через локально установленный markitdown."""
    from markitdown import MarkItDown

    md = MarkItDown(enable_plugins=True)
    result = md.convert(path)
    return result.markdown


def _mcp_to_markdown(path: str, mcp_url: str) -> str:
    """
    Конвертация через MCP-сервер MarkItDown (инструмент convert_to_markdown).

    Использует streamable-HTTP транспорт (эндпоинт ``/mcp``). Файл передаётся
    как ``file:`` URI, поэтому путь должен быть виден серверу (общий том
    ``shared_workspace``).
    """
    import asyncio

    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    file_uri = Path(path).absolute().as_uri()

    async def _run() -> str:
        async with streamablehttp_client(mcp_url) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                resp = await session.call_tool(
                    "convert_to_markdown", {"uri": file_uri}
                )
                # resp.content — список блоков; берём текстовые.
                parts = [
                    getattr(block, "text", "")
                    for block in resp.content
                    if getattr(block, "type", None) == "text"
                ]
                return "\n".join(p for p in parts if p)

    return asyncio.run(_run())


def to_markdown(path: str, *, mcp_url: Optional[str] = None) -> str:
    """
    Вернуть Markdown-представление документа.

    :param path: путь к файлу (PDF, DOCX, XLSX, PPTX, HTML, изображение, ...).
    :param mcp_url: URL streamable-HTTP эндпоинта MCP-сервера. Если задан и
        ``USE_MCP`` включён — пробуем сервер, при ошибке откатываемся локально.
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"Файл не найден: {path}")

    use_mcp = os.getenv("USE_MCP", "").strip().lower() in ("1", "true", "yes")
    mcp_url = mcp_url or os.getenv("MCP_SERVER_URL")

    if use_mcp and mcp_url:
        try:
            return _mcp_to_markdown(path, mcp_url)
        except Exception as exc:  # noqa: BLE001 — сознательный откат
            print(f"[convert] MCP недоступен ({exc}); откат на локальный markitdown")

    return _local_to_markdown(path)
