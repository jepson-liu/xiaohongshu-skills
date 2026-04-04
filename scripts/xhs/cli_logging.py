"""CLI 入口共用：控制台（stderr）+ 仓库根目录 logs 下 UTF-8 文件。"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path

# scripts/xhs/cli_logging.py → 仓库根
_REPO_ROOT = Path(__file__).resolve().parents[2]


def setup_cli_logging(
    log_file_prefix: str,
    *,
    level: int = logging.INFO,
    logs_dir: Path | None = None,
) -> Path:
    """配置 root logger：stderr 与日志文件双写；返回本次日志文件路径。

    会移除 root 已有 handler，避免重复行（请在进程内只调用一次）。"""
    root = logging.getLogger()
    root.setLevel(level)

    for h in root.handlers[:]:
        root.removeHandler(h)
        h.close()

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    base = logs_dir if logs_dir is not None else _REPO_ROOT / "logs"
    base.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d")
    log_path = base / f"{log_file_prefix}_{ts}.log"

    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(fmt)
    stream.setLevel(level)

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(fmt)
    file_handler.setLevel(level)

    root.addHandler(stream)
    root.addHandler(file_handler)

    return log_path
