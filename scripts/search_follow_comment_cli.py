"""搜索 → 随机多候选关注；已关注则换帖 → 评论。"""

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
from xhs.errors import NoFeedsError
from xhs.human import sleep_human_startup_seconds
from xhs.search_follow_comment import search_follow_comment_feeds
from xhs.types import FilterOption

if TYPE_CHECKING:
    from xhs.cdp import Page

logger = logging.getLogger(__name__)

# 未指定关键词或仅希望随机时，从此池择一（与调度器默认行为一致）
DEFAULT_KEYWORD_POOL: tuple[str, ...] = (
    "互关",
    "交朋友",
    "交个朋友",
)

DEFAULT_KEYWORD = DEFAULT_KEYWORD_POOL[0]

# 搜索页弹窗内：从前 N 条中随机最多操作 M 篇（关注 + 评论），与 search_follow_comment_feeds 一致
DEFAULT_MODAL_FOLLOW_COMMENT_COUNT = 3
DEFAULT_MODAL_CANDIDATE_POOL_SIZE = 5


def pick_search_keyword(spec: str) -> str:
    """解析关键词：空则从 DEFAULT_KEYWORD_POOL 随机；多个用逗号/顿号分隔则随机其一；单个则固定。"""
    s = spec.strip().replace("、", ",").replace("，", ",")
    if not s:
        return random.choice(DEFAULT_KEYWORD_POOL)
    parts = [p.strip() for p in s.split(",") if p.strip()]
    if not parts:
        return random.choice(DEFAULT_KEYWORD_POOL)
    if len(parts) == 1:
        return parts[0]
    return random.choice(parts)


# 评论由「已关注…」一条 + 短句一条随机拼接（换行连接）
_COMMENT_PRIMARY_LINES: tuple[str, ...] = (
    "愿与看到此消息的您结交朋友，關注必茴✨",
    "愿与看到此消息的您结交朋友，關注必茴🚗",
    "愿与看到此消息的您结交朋友，關注必茴💻",
    "愿与看到此消息的您结交朋友，關注必茴👀",
    "愿与看到此消息的您结交朋友，關注必茴🔗",
    "愿与看到此消息的您结交朋友，關注必茴☕",
    "愿与看到此消息的您结交朋友，關注必茴🎉",
    "愿与看到此消息的您结交朋友，關注必茴👍",
    "愿与看到此消息的您结交朋友，關注必茴🚀",
    "愿与看到此消息的您结交朋友，關注必茴🧡",
)

# 兼容旧用法：未指定评论时的首句样式（实际自动评论请用 build_random_comment）
DEFAULT_COMMENT = _COMMENT_PRIMARY_LINES[0]


def build_random_comment(rng: random.Random | None = None) -> str:
    """从两组文案各随机选一行，用换行拼接。"""
    r = rng if rng is not None else random
    return f"{r.choice(_COMMENT_PRIMARY_LINES)}"


def run_search_follow_comment(
    page: Page,
    keyword: str,
    comment: str | None = None,
    *,
    filter_option: FilterOption | None = None,
    startup_delay_seconds: tuple[int, int] | None = None,
    modal_follow_comment_count: int | None = None,
    modal_candidate_pool_size: int | None = None,
    rng: random.Random | None = None,
) -> dict:
    """搜索并在结果页弹窗内完成关注与评论；返回值仅含实际成功的笔记。

    使用 ``search_follow_comment_feeds`` 的弹窗流程，不再跳转独立详情页。
    """
    r = rng if rng is not None else random

    if startup_delay_seconds is not None:
        lo, hi = startup_delay_seconds
        delay = sleep_human_startup_seconds(lo, hi, rng=r)
        logger.info("启动人性化延迟 %.2f 秒（范围 %s–%s）", delay, lo, hi)

    count = (
        DEFAULT_MODAL_FOLLOW_COMMENT_COUNT
        if modal_follow_comment_count is None
        else modal_follow_comment_count
    )
    pool = (
        DEFAULT_MODAL_CANDIDATE_POOL_SIZE
        if modal_candidate_pool_size is None
        else modal_candidate_pool_size
    )
    if count < 1:
        raise ValueError("modal_follow_comment_count 须 >= 1")
    if pool < 1:
        raise ValueError("modal_candidate_pool_size 须 >= 1")

    text = comment if comment is not None else build_random_comment(rng=r)
    filter_desc = filter_option if filter_option is not None else "默认（未指定筛选）"

    feeds = search_follow_comment_feeds(
        page,
        keyword,
        filter_option,
        modal_follow_comment_count=count,
        modal_follow_comment_text=text,
        modal_candidate_pool_size=pool,
        rng=r,
    )

    logger.info(
        "搜索「%s」弹窗内完成关注+评论 %s 条（候选池前 %s 条），条件：%s",
        keyword,
        len(feeds),
        pool,
        filter_desc,
    )

    base: dict = {
        "success": bool(feeds),
        "keyword": keyword,
        "comment": text,
        "modal_follow_comment_count": count,
        "modal_candidate_pool_size": pool,
        "interacted_count": len(feeds),
        "feeds": [f.to_dict() for f in feeds],
    }
    if not feeds:
        base["error"] = "有搜索结果但本轮未能完成任何弹窗内关注与评论"
    return base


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


def _parse_filter_ns(ns: argparse.Namespace) -> FilterOption | None:
    filter_opt = FilterOption(
        sort_by=ns.sort_by or "",
        note_type=ns.note_type or "",
        publish_time=ns.publish_time or "",
        search_scope=ns.search_scope or "未看过",
        location=ns.location or "",
    )
    has_filter = any(
        [
            filter_opt.sort_by,
            filter_opt.note_type,
            filter_opt.publish_time,
            filter_opt.search_scope,
            filter_opt.location,
        ],
    )
    return filter_opt if has_filter else None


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
    """独立运行：连接 Bridge → 随机延迟 → 搜索/关注/评论，打印 JSON 后退出。"""
    log_path = setup_cli_logging("search_follow_comment_cli")
    logger.info("日志文件: %s", log_path)
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="搜索 → 在结果页弹窗内关注并评论（仅返回实际成功的笔记）",
    )
    parser.add_argument("--keyword", default=DEFAULT_KEYWORD, help="搜索关键词")
    parser.add_argument(
        "--comment",
        default="",
        help="弹窗内评论正文；省略则从文案库随机一行",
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
        default=5,
        help="启动随机延迟下限（秒），默认 5s",
    )
    parser.add_argument(
        "--startup-delay-max-sec",
        type=int,
        default=30,
        help="启动随机延迟上限（秒），默认 30s",
    )
    parser.add_argument("--sort-by", help="排序: 综合|最新|最多点赞|最多评论|最多收藏")
    parser.add_argument("--note-type", help="类型: 不限|视频|图文")
    parser.add_argument("--publish-time", help="时间: 不限|一天内|一周内|半年内")
    parser.add_argument("--search-scope", help="范围: 不限|已看过|未看过|已关注")
    parser.add_argument("--location", help="位置: 不限|同城|附近")
    parser.add_argument(
        "--modal-follow-count",
        type=int,
        default=DEFAULT_MODAL_FOLLOW_COMMENT_COUNT,
        help=(
            f"从前 N 条搜索结果中随机最多操作几条（弹窗内关注+评论），默认 "
            f"{DEFAULT_MODAL_FOLLOW_COMMENT_COUNT}"
        ),
    )
    parser.add_argument(
        "--modal-candidate-pool",
        type=int,
        default=DEFAULT_MODAL_CANDIDATE_POOL_SIZE,
        help=f"随机池：只从前几条结果里抽，默认 {DEFAULT_MODAL_CANDIDATE_POOL_SIZE}",
    )
    ns = parser.parse_args(argv)

    comment = ns.comment.strip() if ns.comment.strip() else None
    if ns.no_startup_delay:
        startup_delay: tuple[int, int] | None = None
    else:
        startup_delay = (ns.startup_delay_min_sec, ns.startup_delay_max_sec)

    filter_option = _parse_filter_ns(ns)

    if ns.modal_follow_count < 1:
        parser.error("modal-follow-count 须 >= 1")
    if ns.modal_candidate_pool < 1:
        parser.error("modal-candidate-pool 须 >= 1")

    from xhs.bridge import BridgePage

    _ensure_bridge_ready(ns.bridge_url)
    page = BridgePage(ns.bridge_url)

    try:
        result = run_search_follow_comment(
            page,
            keyword=ns.keyword,
            comment=comment,
            filter_option=filter_option,
            startup_delay_seconds=startup_delay,
            modal_follow_comment_count=ns.modal_follow_count,
            modal_candidate_pool_size=ns.modal_candidate_pool,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except NoFeedsError:
        logger.warning("没有搜索到可用的笔记")
        print(
            json.dumps(
                {"success": False, "error": "没有搜索到可用的笔记"},
                ensure_ascii=False,
                indent=2,
            ),
        )
    except Exception as e:
        logger.exception("执行失败")
        print(
            json.dumps({"success": False, "error": str(e)}, ensure_ascii=False, indent=2),
        )


if __name__ == "__main__":
    main()
