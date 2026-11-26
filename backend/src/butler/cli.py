"""CLI 入口：python -m butler.cli <command>"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 支持直接 python -m butler.cli 运行，无需外部设置 PYTHONPATH
_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from .config import load_env
from .observability import configure, error
from .registry import Registry
from .runner import run_due, run_one
from .scheduler import schedule_report
from .storage import get_storage


def _print_json(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="butler", description="Personal Butler 调度器")
    parser.add_argument("--env", default=None, help=".env 文件路径")
    parser.add_argument("--log-level", default="INFO")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="列出所有任务与下次执行时间")
    runp = sub.add_parser("run", help="执行到期任务")
    runp.add_argument("--task", help="只执行指定任务")
    runp.add_argument("--dry", action="store_true")
    runp.add_argument("--force", action="store_true", help="强制执行禁用任务")
    runp.add_argument("--window", type=int, default=15, help="到期窗口分钟数")
    sub.add_parser("results", help="查看执行记录")
    sub.add_parser("notices", help="查看待推送通知")
    sub.add_parser("serve", help="启动轮询 API 服务")

    args = parser.parse_args(argv)
    load_env(args.env)
    configure(args.log_level)
    registry = Registry()
    storage = get_storage()

    try:
        if args.cmd == "list":
            _print_json(schedule_report(registry))

        elif args.cmd == "run":
            if args.task:
                result = run_one(registry, storage, args.task, dry_run=args.dry, force=args.force)
                _print_json(result.to_dict() if result else "task not found")
            else:
                results = run_due(registry, storage, window_min=args.window, dry_run=args.dry)
                _print_json([r.to_dict() for r in results])

        elif args.cmd == "results":
            _print_json([r.to_dict() for r in storage.read_results()])

        elif args.cmd == "notices":
            _print_json([n.to_dict() for n in storage.read_notices()])

        elif args.cmd == "serve":
            import uvicorn
            uvicorn.run("butler.api:app", host="0.0.0.0", port=8000, reload=False)

        return 0
    except Exception as exc:
        error("cli_error", cmd=args.cmd, error=str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
