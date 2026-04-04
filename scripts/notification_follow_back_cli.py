"""通知页「新增关注」一键回关（可多枚），独立 CLI。"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from xhs.cli_logging import setup_cli_logging
from xhs.errors import XHSError
from xhs.notification_follow_back import follow_back_new_followers

if TYPE_CHECKING:
    from xhs.cdp import Page

logger = logging.getLogger(__name__)


def run_notification_follow_back(
    page: Page,
    *,
    startup_delay_seconds: tuple[int, int] | None = None,
    rng: random.Random | None = None,
) -> dict:
    """连接 Bridge 后执行回关，返回 JSON 可用的字典。"""
    r = rng if rng is not None else random

    if startup_delay_seconds is not None:
        lo, hi = startup_delay_seconds
        delay = r.randint(lo, hi)
        logger.info("启动随机延迟 %s 秒（范围 %s–%s）", delay, lo, hi)
        time.sleep(float(delay))

    result = follow_back_new_followers(page)
    return result.to_dict()


def _open_chrome() -> None:
    """尝试启动 Chrome 浏览器（与 cli 一致）。"""
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for path in candidates:
        if os.path.exists(path):
            subprocess.Popen([path])
            return
    for cmd in [["open", "-a", "Google Chrome"], ["google-chrome"], ["chromium-browser"]]:
        try:
            subprocess.Popen(cmd)
            return
        except FileNotFoundError:
            continue
    logger.warning("找不到 Chrome，请手动打开浏览器")


def _ensure_bridge_ready(bridge_url: str) -> None:
    """确保 bridge 与扩展就绪（standalone 入口使用，不依赖 cli）。"""
    from xhs.bridge import BridgePage

    probe = BridgePage(bridge_url)
    if not probe.is_server_running():
        logger.info("Bridge server 未运行，正在启动...")
        scripts_dir = Path(__file__).resolve().parent
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE  # type: ignore[attr-defined]
        subprocess.Popen(
            [sys.executable, str(scripts_dir / "bridge_server.py")],
            **kwargs,
        )
        for _ in range(10):
            time.sleep(1)
            if probe.is_server_running():
                logger.info("Bridge server 已启动")
                break
        else:
            logger.warning("Bridge server 启动超时，请手动运行 bridge_server.py")

    if probe.is_extension_connected():
        return

    logger.info("浏览器扩展未连接，正在打开 Chrome...")
    _open_chrome()
    for _ in range(20):
        time.sleep(1)
        if probe.is_extension_connected():
            logger.info("浏览器扩展已连接")
            return
    logger.warning("等待扩展连接超时，请确认 Chrome 已安装 XHS Bridge 扩展并已启用")


def main(argv: list[str] | None = None) -> None:
    """独立运行：连接 Bridge → 可选随机延迟 → 通知页回关，打印 JSON 后退出。"""
    log_path = setup_cli_logging("notification_follow_back_cli")
    logger.info("日志文件: %s", log_path)
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="打开通知页「新增关注」，依次点击所有「回关」按钮",
    )
    parser.add_argument("--bridge-url", default="ws://localhost:9333", help="Bridge WebSocket 地址")
    parser.add_argument(
        "--no-startup-delay",
        action="store_true",
        help="跳过启动随机延迟",
    )
    parser.add_argument(
        "--startup-delay-min-sec",
        type=int,
        default=60,
        help="启动随机延迟下限（秒），默认 60",
    )
    parser.add_argument(
        "--startup-delay-max-sec",
        type=int,
        default=300,
        help="启动随机延迟上限（秒），默认 300",
    )
    ns = parser.parse_args(argv)

    if ns.no_startup_delay:
        startup_delay: tuple[int, int] | None = None
    else:
        startup_delay = (ns.startup_delay_min_sec, ns.startup_delay_max_sec)

    from xhs.bridge import BridgePage

    _ensure_bridge_ready(ns.bridge_url)
    page = BridgePage(ns.bridge_url)

    try:
        result = run_notification_follow_back(
            page,
            startup_delay_seconds=startup_delay,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0 if result.get("success") else 2)
    except XHSError as e:
        logger.error("%s", e)
        print(
            json.dumps(
                {"success": False, "clicked_count": 0, "message": "", "error": str(e)},
                ensure_ascii=False,
                indent=2,
            ),
        )
        sys.exit(2)
    except Exception as e:
        logger.exception("执行失败")
        print(
            json.dumps(
                {"success": False, "clicked_count": 0, "message": "", "error": str(e)},
                ensure_ascii=False,
                indent=2,
            ),
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
