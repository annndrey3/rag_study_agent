"""
Диспетчер задач: превращает декларативную JobSpec в вызов конкретной операции.

Формат задачи (JSON), который кладётся в workspace как ``<name>.job.json``::

    {
      "operation": "pdf.merge",
      "inputs": ["a.pdf", "b.pdf"],
      "output": "merged.pdf",
      "params": {}
    }

Пути в inputs/output/output_dir разрешаются относительно рабочей папки
(workspace), абсолютные пути берутся как есть.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import convert, pdf_ops, images, ocr


# --------------------------------------------------------------------------- #
# Модели
# --------------------------------------------------------------------------- #
@dataclass
class JobSpec:
    operation: str
    inputs: List[str] = field(default_factory=list)
    output: Optional[str] = None
    output_dir: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)
    workspace: str = "."

    @classmethod
    def from_dict(cls, data: Dict[str, Any], workspace: str = ".") -> "JobSpec":
        raw_inputs = data.get("inputs") or ([data["input"]] if data.get("input") else [])
        return cls(
            operation=data["operation"],
            inputs=list(raw_inputs),
            output=data.get("output"),
            output_dir=data.get("output_dir"),
            params=data.get("params", {}) or {},
            workspace=workspace,
        )

    def resolve(self, path: str) -> str:
        if os.path.isabs(path):
            return path
        return os.path.join(self.workspace, path)

    @property
    def in_paths(self) -> List[str]:
        return [self.resolve(p) for p in self.inputs]

    @property
    def first_in(self) -> str:
        if not self.inputs:
            raise ValueError(f"Операция '{self.operation}' требует входной файл")
        return self.resolve(self.inputs[0])

    def out_path(self, default_name: str) -> str:
        return self.resolve(self.output or default_name)

    def out_dir(self, default_name: str) -> str:
        return self.resolve(self.output_dir or self.output or default_name)


@dataclass
class JobResult:
    operation: str
    ok: bool
    outputs: List[str] = field(default_factory=list)
    error: Optional[str] = None
    info: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# Адаптеры операций: (spec) -> (outputs, info)
# --------------------------------------------------------------------------- #
def _stem(path: str) -> str:
    return Path(path).stem


def _op_convert(s: JobSpec):
    src = s.first_in
    out = s.out_path(_stem(src) + ".md")
    md = convert.to_markdown(src, mcp_url=s.params.get("mcp_url"))
    Path(out).write_text(md, encoding="utf-8")
    return [out], {"chars": len(md)}


def _op_merge(s: JobSpec):
    return pdf_ops.merge(s.in_paths, s.out_path("merged.pdf")), None


def _op_split(s: JobSpec):
    return pdf_ops.split(
        s.first_in, s.out_dir(_stem(s.first_in) + "_pages"),
        ranges=s.params.get("ranges"),
    ), None


def _op_delete_pages(s: JobSpec):
    return pdf_ops.delete_pages(
        s.first_in, s.out_path(_stem(s.first_in) + "_trimmed.pdf"),
        s.params["pages"],
    ), None


def _op_rotate(s: JobSpec):
    return pdf_ops.rotate(
        s.first_in, s.out_path(_stem(s.first_in) + "_rotated.pdf"),
        degrees=int(s.params.get("degrees", 90)),
        pages=s.params.get("pages", ""),
    ), None


def _op_extract_text(s: JobSpec):
    return pdf_ops.extract_text(
        s.first_in, s.out_path(_stem(s.first_in) + ".txt")
    ), None


def _op_extract_images(s: JobSpec):
    return pdf_ops.extract_images(
        s.first_in, s.out_dir(_stem(s.first_in) + "_images")
    ), None


def _op_pdf_to_images(s: JobSpec):
    return pdf_ops.pdf_to_images(
        s.first_in, s.out_dir(_stem(s.first_in) + "_render"),
        dpi=int(s.params.get("dpi", 150)),
    ), None


def _op_compress(s: JobSpec):
    return pdf_ops.compress(
        s.first_in, s.out_path(_stem(s.first_in) + "_compressed.pdf")
    ), None


def _op_watermark(s: JobSpec):
    return pdf_ops.watermark(
        s.first_in, s.out_path(_stem(s.first_in) + "_wm.pdf"),
        text=s.params.get("text", "CONFIDENTIAL"),
        opacity=float(s.params.get("opacity", 0.15)),
        fontsize=int(s.params.get("fontsize", 48)),
    ), None


def _op_encrypt(s: JobSpec):
    return pdf_ops.encrypt(
        s.first_in, s.out_path(_stem(s.first_in) + "_enc.pdf"),
        password=s.params["password"], owner=s.params.get("owner"),
    ), None


def _op_decrypt(s: JobSpec):
    return pdf_ops.decrypt(
        s.first_in, s.out_path(_stem(s.first_in) + "_dec.pdf"),
        password=s.params["password"],
    ), None


def _op_repair(s: JobSpec):
    return pdf_ops.repair(
        s.first_in, s.out_path(_stem(s.first_in) + "_repaired.pdf")
    ), None


def _op_pdf_info(s: JobSpec):
    return [], pdf_ops.info(s.first_in)


def _op_ocr_pdf(s: JobSpec):
    return ocr.ocr_pdf(
        s.first_in, s.out_path(_stem(s.first_in) + "_ocr.pdf"),
        language=s.params.get("language", "eng+rus"),
        force=bool(s.params.get("force", False)),
    ), None


def _op_ocr_image(s: JobSpec):
    return ocr.ocr_image(
        s.first_in, s.out_path(_stem(s.first_in) + ".txt"),
        language=s.params.get("language", "eng+rus"),
    ), None


def _op_image_convert(s: JobSpec):
    fmt = s.params.get("format", "png")
    return images.convert_image(
        s.first_in, s.out_path(f"{_stem(s.first_in)}.{fmt}")
    ), None


def _op_image_resize(s: JobSpec):
    return images.resize_image(
        s.first_in, s.out_path(_stem(s.first_in) + "_resized" + Path(s.first_in).suffix),
        width=s.params.get("width"), height=s.params.get("height"),
        scale=s.params.get("scale"),
    ), None


def _op_image_compress(s: JobSpec):
    return images.compress_image(
        s.first_in, s.out_path(_stem(s.first_in) + "_min.jpg"),
        quality=int(s.params.get("quality", 70)),
    ), None


def _op_images_to_pdf(s: JobSpec):
    return images.images_to_pdf(s.in_paths, s.out_path("images.pdf")), None


OPERATIONS: Dict[str, Callable[[JobSpec], Any]] = {
    "convert": _op_convert,
    "pdf.merge": _op_merge,
    "pdf.split": _op_split,
    "pdf.delete_pages": _op_delete_pages,
    "pdf.rotate": _op_rotate,
    "pdf.extract_text": _op_extract_text,
    "pdf.extract_images": _op_extract_images,
    "pdf.to_images": _op_pdf_to_images,
    "pdf.compress": _op_compress,
    "pdf.watermark": _op_watermark,
    "pdf.encrypt": _op_encrypt,
    "pdf.decrypt": _op_decrypt,
    "pdf.repair": _op_repair,
    "pdf.info": _op_pdf_info,
    "ocr.pdf": _op_ocr_pdf,
    "ocr.image": _op_ocr_image,
    "image.convert": _op_image_convert,
    "image.resize": _op_image_resize,
    "image.compress": _op_image_compress,
    "image.to_pdf": _op_images_to_pdf,
}


# --------------------------------------------------------------------------- #
# Публичный API
# --------------------------------------------------------------------------- #
def dispatch(spec: JobSpec) -> JobResult:
    """Выполнить одну задачу, вернуть результат (исключения не пробрасываются)."""
    handler = OPERATIONS.get(spec.operation)
    if handler is None:
        return JobResult(
            operation=spec.operation,
            ok=False,
            error=f"Неизвестная операция '{spec.operation}'. "
            f"Доступно: {', '.join(sorted(OPERATIONS))}",
        )
    try:
        outputs, info = handler(spec)
        return JobResult(
            operation=spec.operation, ok=True, outputs=outputs or [], info=info
        )
    except Exception as exc:  # noqa: BLE001 — отчёт вместо падения воркера
        return JobResult(operation=spec.operation, ok=False, error=str(exc))


def run_job_file(path: str, workspace: str) -> JobResult:
    """Загрузить *.job.json и выполнить."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return dispatch(JobSpec.from_dict(data, workspace=workspace))
