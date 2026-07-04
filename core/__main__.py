"""
CLI платформенного ядра «сети скилов».

    python -m core skills            # список скилов по категориям
    python -m core health            # статус LLM-шлюза (тиры/провайдеры)
    python -m core run <skill> --arg k=v ...
    python -m core goal "сконвертируй все pdf" --workspace ./ws
"""

from __future__ import annotations

import argparse
import json
import sys

from .llm import LLMGateway
from .registry import build_registry
from .orchestrator import Router


def _parse_arg(raw: str):
    if "=" not in raw:
        raise argparse.ArgumentTypeError(f"--arg ожидает key=value: {raw}")
    key, val = raw.split("=", 1)
    try:
        return key, json.loads(val)
    except json.JSONDecodeError:
        return key, val


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="core", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("skills", help="список скилов")
    sub.add_parser("health", help="статус LLM-шлюза")

    pr = sub.add_parser("run", help="выполнить один скил")
    pr.add_argument("skill")
    pr.add_argument("--arg", action="append", default=[], type=_parse_arg)
    pr.add_argument("--workspace", default=".")

    pg = sub.add_parser("goal", help="спланировать и выполнить цель")
    pg.add_argument("goal")
    pg.add_argument("--workspace", default=".")

    args = p.parse_args(argv)

    if args.cmd == "skills":
        reg = build_registry()
        for cat, names in reg.by_category().items():
            print(f"\n[{cat}]")
            for n in names:
                s = reg.get(n)
                tier = f" (tier={s.tier})" if s.tier else ""
                print(f"  {n:22} — {s.description}{tier}")
        print(f"\nВсего скилов: {len(reg.names())}")
        return 0

    if args.cmd == "health":
        print(json.dumps(LLMGateway().health(), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "run":
        import inspect
        reg = build_registry()
        kwargs = dict(args.arg)
        handler = reg.get(args.skill).handler
        try:
            accepts_ws = "workspace" in inspect.signature(handler).parameters
        except (TypeError, ValueError):
            accepts_ws = False
        if accepts_ws:
            kwargs.setdefault("workspace", args.workspace)
        out = reg.run(args.skill, **kwargs)
        print(json.dumps(out, ensure_ascii=False, indent=2) if not isinstance(out, str) else out)
        return 0

    if args.cmd == "goal":
        router = Router(workspace=args.workspace)
        result = router.run(args.goal)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
