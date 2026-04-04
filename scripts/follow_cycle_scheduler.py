"""搜索-关注-评论 与 通知回关 合并定时任务。

每轮：先搜索/关注/评论，固定间隔后再回关；同一 Bridge 页顺序执行，避免双调度并行冲突。
单轮内任一步异常仅记录日志，不中断后续步骤与后续轮次。
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import UTC, datetime

import notification_follow_back_cli as nfb_cli
import search_follow_comment_cli as sfc_cli
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger
from xhs.bridge import BridgePage
from xhs.cli_logging import setup_cli_logging
from xhs.errors import NoFeedsError, XHSError
from xhs.types import FilterOption

logger = logging.getLogger(__name__)

_DEFAULT_HOUR_START = 8
_DEFAULT_HOUR_END = 23
_DEFAULT_INTERVAL_MINUTES = 30
_DEFAULT_GAP_MINUTES = 3


def _in_allowed_local_hours(now: datetime, hour_start: int, hour_end: int) -> bool:
    """当地时间的「时」是否在 [hour_start, hour_end]（闭区间）内。"""
    return hour_start <= now.hour <= hour_end


def _run_search_step(
    page: BridgePage,
    keyword: str,
    comment: str | None,
    filter_option: FilterOption | None,
    startup_delay_seconds: tuple[int, int] | None,
) -> None:
    try:
        result = sfc_cli.run_search_follow_comment(
            page,
            keyword=keyword,
            comment=comment,
            filter_option=filter_option,
            startup_delay_seconds=startup_delay_seconds,
        )
        logger.info("搜索关注评论完成: success=%s", result.get("success"))
    except NoFeedsError:
        logger.warning("没有搜索到可用的笔记")
    except XHSError as e:
        logger.error("搜索关注评论失败: %s", e)
    except Exception:
        logger.exception("搜索关注评论执行异常")


def _run_follow_back_step(page: BridgePage) -> None:
    try:
        result = nfb_cli.run_notification_follow_back(
            page,
            startup_delay_seconds=None,
        )
        logger.info("回关结果: %s", result)
    except XHSError as e:
        logger.error("%s", e)
    except Exception:
        logger.exception("回关执行异常")


def _run_cycle(
    bridge_url: str,
    keyword: str,
    comment: str | None,
    filter_option: FilterOption | None,
    startup_delay_seconds: tuple[int, int] | None,
    gap_minutes: float,
) -> None:
    try:
        nfb_cli._ensure_bridge_ready(bridge_url)
    except Exception:
        logger.exception("Bridge 就绪检查异常，本轮回跳过")
        return

    try:
        page = BridgePage(bridge_url)
    except Exception:
        logger.exception("创建 Bridge 页失败，本轮回跳过")
        return

    _run_search_step(page, keyword, comment, filter_option, startup_delay_seconds)

    gap_sec = max(0.0, float(gap_minutes) * 60.0)
    logger.info("两步骤间隔等待 %.2f 分钟（%.0f 秒）后执行回关", gap_minutes, gap_sec)
    try:
        time.sleep(gap_sec)
    except Exception:
        logger.exception("间隔等待异常，仍尝试执行回关")

    _run_follow_back_step(page)


def main(argv: list[str] | None = None) -> None:
    log_path = setup_cli_logging("follow_cycle_scheduler")
    logger.info("日志文件: %s", log_path)

    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description=(
            "合并定时：每轮先 search_follow_comment，再间隔固定时间后 notification_follow_back；"
            f"每 {_DEFAULT_INTERVAL_MINUTES} 分钟一轮，两步骤间隔 {_DEFAULT_GAP_MINUTES} 分钟；"
            f"仅当地 {_DEFAULT_HOUR_START}–{_DEFAULT_HOUR_END} 点（默认）内执行整轮。"
        ),
    )
    parser.add_argument("--bridge-url", default="ws://localhost:9333", help="Bridge WebSocket 地址")
    parser.add_argument(
        "--hour-start",
        type=int,
        default=_DEFAULT_HOUR_START,
        help=f"允许执行的最早当地小时（0–23），默认 {_DEFAULT_HOUR_START}",
    )
    parser.add_argument(
        "--hour-end",
        type=int,
        default=_DEFAULT_HOUR_END,
        help=f"允许执行的最晚当地小时（0–23），默认 {_DEFAULT_HOUR_END}",
    )
    parser.add_argument(
        "--interval-minutes",
        type=float,
        default=float(_DEFAULT_INTERVAL_MINUTES),
        help=f"每多少分钟触发一整轮（搜索→间隔→回关），默认 {_DEFAULT_INTERVAL_MINUTES}",
    )
    parser.add_argument(
        "--gap-minutes",
        type=float,
        default=float(_DEFAULT_GAP_MINUTES),
        help=f"搜索任务与回关任务之间的等待（分钟），默认 {_DEFAULT_GAP_MINUTES}",
    )
    parser.add_argument(
        "--keyword",
        default="",
        help=("搜索关键词；多个用逗号或顿号分隔时每次触发随机其一；省略或为空则从内建词池随机"),
    )
    parser.add_argument(
        "--comment",
        default="",
        help="评论内容；省略则与 search_follow_comment_cli 相同随机文案",
    )
    parser.add_argument(
        "--startup-delay",
        action="store_true",
        help="每轮搜索步骤前先随机等待（秒范围见 min/max，默认关）",
    )
    parser.add_argument("--startup-delay-min-sec", type=int, default=60)
    parser.add_argument("--startup-delay-max-sec", type=int, default=300)
    parser.add_argument("--sort-by", help="排序: 综合|最新|最多点赞|最多评论|最多收藏")
    parser.add_argument("--note-type", help="类型: 不限|视频|图文")
    parser.add_argument("--publish-time", help="时间: 不限|一天内|一周内|半年内")
    parser.add_argument("--search-scope", help="范围: 不限|已看过|未看过|已关注")
    parser.add_argument("--location", help="位置: 不限|同城|附近")
    parser.add_argument(
        "--skip-initial-run",
        action="store_true",
        help="不在启动后立即执行第一轮（仅按间隔等待首轮）",
    )
    ns = parser.parse_args(argv)

    if not (0 <= ns.hour_start <= 23 and 0 <= ns.hour_end <= 23):
        parser.error("hour-start / hour-end 须在 0–23")
    if ns.hour_start > ns.hour_end:
        parser.error("hour-start 不能大于 hour-end（不支持跨午夜区间）")
    if ns.interval_minutes < 1:
        parser.error("interval-minutes 须 >= 1")
    if ns.gap_minutes < 0:
        parser.error("gap-minutes 须 >= 0")
    if ns.startup_delay and ns.startup_delay_min_sec > ns.startup_delay_max_sec:
        parser.error("startup-delay-min-sec 不能大于 startup-delay-max-sec")

    comment = ns.comment.strip() if ns.comment.strip() else None
    startup_delay: tuple[int, int] | None = None
    if ns.startup_delay:
        startup_delay = (ns.startup_delay_min_sec, ns.startup_delay_max_sec)

    filter_option = sfc_cli._parse_filter_ns(ns)

    scheduler = BlockingScheduler()

    def _tick() -> None:
        try:
            now_local = datetime.now().astimezone()
            if not _in_allowed_local_hours(now_local, ns.hour_start, ns.hour_end):
                logger.info(
                    "当前本地时间 %s 不在允许时段 %s:00–%s:00，跳过本轮",
                    now_local.strftime("%H:%M"),
                    ns.hour_start,
                    ns.hour_end,
                )
                return
            kw = sfc_cli.pick_search_keyword(ns.keyword)
            logger.info("本轮关键词: %s", kw)
            _run_cycle(
                ns.bridge_url,
                kw,
                comment,
                filter_option,
                startup_delay,
                ns.gap_minutes,
            )
        except Exception:
            logger.exception("定时轮次异常（已捕获），调度继续运行")

    # IntervalTrigger 接受 float seconds via minutes= can be fractional
    interval_min = float(ns.interval_minutes)
    job_kwargs: dict = {
        "trigger": IntervalTrigger(minutes=interval_min),
        "id": "follow_cycle",
        "max_instances": 1,
        "coalesce": True,
        "replace_existing": True,
    }
    if not ns.skip_initial_run:
        job_kwargs["next_run_time"] = datetime.now(UTC)

    scheduler.add_job(_tick, **job_kwargs)

    kw_hint = ns.keyword.strip() if ns.keyword.strip() else "（内建词池随机）"
    logger.info(
        "已启动合并调度：每 %s 分钟一整轮；当地 %s:00–%s:00 内执行；"
        "轮内先搜索关注评论，间隔 %s 分钟后回关；关键词「%s」。Ctrl+C 退出。",
        interval_min,
        ns.hour_start,
        ns.hour_end,
        ns.gap_minutes,
        kw_hint,
    )

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("调度已停止")


if __name__ == "__main__":
    main()
