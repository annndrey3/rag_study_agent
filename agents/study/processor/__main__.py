"""
CLI движка обработчика файлов.

Примеры::

    python -m processor convert doc.pdf -o doc.md
    python -m processor pdf.merge a.pdf b.pdf -o merged.pdf
    python -m processor pdf.split report.pdf --param ranges='["1-3","4-8"]'
    python -m processor pdf.to_images scan.pdf --param dpi=200
    python -m processor image.resize photo.png --param scale=0.5
    python -m processor ops           # список операций
"""

from __future__ import annotations

import argparse
import json
import sys

from .jobs import JobSpec, dispatch, OPERATIONS


def _parse_param(raw: str):
    """Разобрать key=value; значение пробуем как JSON, иначе строка."""
    if "=" not in raw:
        raise argparse.ArgumentTypeError(f"--param ожидает key=value, получено: {raw}")
    key, val = raw.split("=", 1)
    try:
        return key, json.loads(val)
    except json.JSONDecodeError:
        return key, val


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="processor", description=__doc__)
    parser.add_argument("operation", help="операция или 'ops' для списка")
    parser.add_argument("inputs", nargs="*", help="входные файлы")
    parser.add_argument("-o", "--output", help="выходной файл")
    parser.add_argument("--output-dir", help="выходная папка")
    parser.add_argument(
        "--param", action="append", default=[], type=_parse_param,
        help="параметр операции key=value (значение как JSON)",
    )
    parser.add_argument("--workspace", default=".", help="база для относительных путей")
    args = parser.parse_args(argv)

    if args.operation in ("ops", "list", "help"):
        print("Доступные операции:\n  " + "\n  ".join(sorted(OPERATIONS)))
        return 0

    spec = JobSpec(
        operation=args.operation,
        inputs=args.inputs,
        output=args.output,
        output_dir=args.output_dir,
        params=dict(args.param),
        workspace=args.workspace,
    )
    result = dispatch(spec)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
