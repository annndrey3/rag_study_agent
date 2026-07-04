"""
Операции с изображениями на Pillow и img2pdf.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence


def convert_image(input: str, output: str) -> List[str]:
    """Конвертировать изображение в формат, заданный расширением output."""
    from PIL import Image

    with Image.open(input) as im:
        target_ext = Path(output).suffix.lower().lstrip(".")
        # JPEG не поддерживает альфу — приводим к RGB.
        if target_ext in ("jpg", "jpeg") and im.mode in ("RGBA", "P", "LA"):
            im = im.convert("RGB")
        im.save(output)
    return [output]


def resize_image(
    input: str,
    output: str,
    width: Optional[int] = None,
    height: Optional[int] = None,
    scale: Optional[float] = None,
) -> List[str]:
    """
    Изменить размер.

    * scale задан      -> масштабирование в scale раз.
    * width и/или height -> точный размер; если задан один — второй
      вычисляется с сохранением пропорций.
    """
    from PIL import Image

    with Image.open(input) as im:
        w, h = im.size
        if scale:
            new_w, new_h = int(w * scale), int(h * scale)
        elif width and height:
            new_w, new_h = width, height
        elif width:
            new_w, new_h = width, round(h * width / w)
        elif height:
            new_w, new_h = round(w * height / h), height
        else:
            raise ValueError("resize: задайте scale, либо width/height")
        im.resize((new_w, new_h), Image.LANCZOS).save(output)
    return [output]


def compress_image(input: str, output: str, quality: int = 70) -> List[str]:
    """Пересжать изображение с заданным качеством (JPEG/WebP)."""
    from PIL import Image

    with Image.open(input) as im:
        if im.mode in ("RGBA", "P", "LA") and Path(output).suffix.lower() in (
            ".jpg",
            ".jpeg",
        ):
            im = im.convert("RGB")
        im.save(output, quality=quality, optimize=True)
    return [output]


def images_to_pdf(inputs: Sequence[str], output: str) -> List[str]:
    """Собрать изображения в единый PDF (без потерь через img2pdf)."""
    if not inputs:
        raise ValueError("images_to_pdf: не переданы изображения")
    try:
        import img2pdf

        with open(output, "wb") as fh:
            fh.write(img2pdf.convert([str(p) for p in inputs]))
    except Exception:
        # Откат на Pillow, если img2pdf недоступен/капризничает.
        from PIL import Image

        imgs = [Image.open(p).convert("RGB") for p in inputs]
        imgs[0].save(output, save_all=True, append_images=imgs[1:])
        for im in imgs:
            im.close()
    return [output]
