"""安装器调用的部署 CLI（stdout 行协议）。

每行以 ``@@`` 开头，后接一段 JSON，供 Electron 安装器解析；其余行原样透传为日志。
只依赖 deploy_probe / deploy_installers，不导入 Agent，保证启动快且无副作用。
"""

from __future__ import annotations

import argparse
import json
import sys

__all__ = ["main"]

_EMIT_PREFIX = "@@"


def _emit(payload: dict) -> None:
    print(_EMIT_PREFIX + json.dumps(payload, ensure_ascii=False), flush=True)


def _log(line: str) -> None:
    print(str(line), flush=True)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="purrcat-deploy", add_help=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check-deps", action="store_true")
    group.add_argument("--deploy", metavar="ITEM")
    return parser


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    args, extra = _build_parser().parse_known_args(argv)
    if extra:
        _emit({"type": "error", "error": f"未知参数: {' '.join(extra)}"})
        return 2

    if args.check_deps:
        from src.utils.deploy_probe import check_all

        _emit({"type": "deps", "items": check_all()})
        return 0

    item = args.deploy
    from src.utils.deploy_tasks import DEPLOY_ITEMS, set_log_sink

    if item not in DEPLOY_ITEMS:
        _emit(
            {"type": "done", "ok": False, "item": item, "error": f"未知部署项: {item}"}
        )
        return 2

    from src.utils.deploy_installers import INSTALLERS

    _emit({"type": "start", "item": item})
    set_log_sink(_log)
    ok = False
    try:
        ok = bool(INSTALLERS[item](item))
    except Exception as exc:  # noqa: BLE001 - 部署失败要把原因回传给安装器
        _log(f"[!] 部署异常: {exc}")
    finally:
        set_log_sink(None)

    _emit({"type": "done", "ok": ok, "item": item})
    return 0 if ok else 1
