"""搜索-关注-评论定时任务：每隔固定间隔触发；仅在当地 8:00–23:00（默认）内执行。

时段外打印跳过日志。逻辑复用 search_follow_comment_cli。

若需与「通知回关」同一进程顺序执行、避免抢浏览器，请用 follow_cycle_scheduler.py。
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import UTC, datetime

import search_follow_comment_cli as sfc_cli
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger
from xhs.cli_logging import setup_cli_logging
from xhs.errors import NoFeedsError
from xhs.types import FilterOption

logger = logging.getLogger(__name__)

_DEFAULT_HOUR_START = 8
_DEFAULT_HOUR_END = 23
_DEFAULT_INTERVAL_MINUTES = 30


def _in_allowed_local_hours(now: datetime, hour_start: int, hour_end: int) -> bool:
    """当地时间的「时」是否在 [hour_start, hour_end]（闭区间）内。"""
    return hour_start <= now.hour <= hour_end


def _scheduled_job(
    bridge_url: str,
    keyword: str,
    comment: str | None,
    filter_option: FilterOption | None,
    startup_delay_seconds: tuple[int, int] | None,
) -> None:
    """单次定时任务：确保 Bridge 后执行搜索/关注/评论。"""
    from xhs.bridge import BridgePage

    sfc_cli._ensure_bridge_ready(bridge_url)
    page = BridgePage(bridge_url)

    try:
        result = sfc_cli.run_search_follow_comment(
            page,
            keyword=keyword,
            comment=comment,
            filter_option=filter_option,
            startup_delay_seconds=startup_delay_seconds,
        )
        logger.info("定时任务完成: success=%s", result.get("success"))
    except NoFeedsError:
        logger.warning("没有搜索到可用的笔记")
    except Exception:
        logger.exception("定时搜索关注评论失败")


def main(argv: list[str] | None = None) -> None:
    log_path = setup_cli_logging("search_follow_comment_scheduler")
    logger.info("日志文件: %s", log_path)

    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description=(
            "定时执行 search_follow_comment：每隔固定间隔触发，"
            f"仅当地 hour 在 {_DEFAULT_HOUR_START}–{_DEFAULT_HOUR_END}（默认）内执行；"
            f"默认间隔 {_DEFAULT_INTERVAL_MINUTES} 分钟。时段外打印跳过日志。"
            "其余参数与 search_follow_comment_cli 一致。"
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
        type=int,
        default=_DEFAULT_INTERVAL_MINUTES,
        help=f"调度间隔（分钟），默认 {_DEFAULT_INTERVAL_MINUTES}",
    )
    parser.add_argument(
        "--keyword",
        default="",
        help=(
            "搜索关键词；多个用逗号或顿号分隔时每次触发随机其一；"
            "省略或为空则从内建词池（互关、交朋友等）随机"
        ),
    )
    parser.add_argument(
        "--comment",
        default="",
        help="评论内容；省略则与 CLI 相同随机文案",
    )
    parser.add_argument(
        "--startup-delay",
        action="store_true",
        help="每次触发后先随机等待再执行（秒范围见 min/max，默认关）",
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
        help="不在启动后立即触发第一次任务（仅按间隔等待首轮）",
    )
    ns = parser.parse_args(argv)

    if not (0 <= ns.hour_start <= 23 and 0 <= ns.hour_end <= 23):
        parser.error("hour-start / hour-end 须在 0–23")
    if ns.hour_start > ns.hour_end:
        parser.error("hour-start 不能大于 hour-end（不支持跨午夜区间）")
    if ns.interval_minutes < 1:
        parser.error("interval-minutes 须 >= 1")
    if ns.startup_delay and ns.startup_delay_min_sec > ns.startup_delay_max_sec:
        parser.error("startup-delay-min-sec 不能大于 startup-delay-max-sec")

    comment = ns.comment.strip() if ns.comment.strip() else None
    startup_delay: tuple[int, int] | None = None
    if ns.startup_delay:
        startup_delay = (ns.startup_delay_min_sec, ns.startup_delay_max_sec)

    filter_option = sfc_cli._parse_filter_ns(ns)

    scheduler = BlockingScheduler()

    def _tick() -> None:
        now_local = datetime.now().astimezone()
        if not _in_allowed_local_hours(now_local, ns.hour_start, ns.hour_end):
            logger.info(
                "当前本地时间 %s 不在允许时段 %s:00–%s:00，跳过本次",
                now_local.strftime("%H:%M"),
                ns.hour_start,
                ns.hour_end,
            )
            return
        kw = sfc_cli.pick_search_keyword(ns.keyword)
        logger.info("本次关键词: %s", kw)
        _scheduled_job(
            ns.bridge_url,
            kw,
            comment,
            filter_option,
            startup_delay,
        )

    job_kwargs: dict = {
        "trigger": IntervalTrigger(minutes=ns.interval_minutes),
        "id": "search_follow_comment",
        "max_instances": 1,
        "coalesce": True,
        "replace_existing": True,
    }
    if not ns.skip_initial_run:
        job_kwargs["next_run_time"] = datetime.now(UTC)

    scheduler.add_job(_tick, **job_kwargs)

    kw_hint = ns.keyword.strip() if ns.keyword.strip() else "（内建词池随机）"
    logger.info(
        "已启动调度：每 %s 分钟一次；当地 %s:00–%s:00 内执行搜索任务，"
        "时段外仅记录跳过日志；关键词规格「%s」。Ctrl+C 退出。",
        ns.interval_minutes,
        ns.hour_start,
        ns.hour_end,
        kw_hint,
    )

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("调度已停止")


if __name__ == "__main__":
    main()
