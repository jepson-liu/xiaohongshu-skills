"""通知回关定时任务：每 30 分钟触发；仅当地 9:00–23:00（默认）内执行。

每次触发后先随机等待 1–5 分钟再执行。逻辑复用 notification_follow_back_cli。

若需与「搜索-关注-评论」同一进程顺序执行、避免抢浏览器，请用 follow_cycle_scheduler.py。
"""

from __future__ import annotations

import argparse
import logging
import random
import sys
import time
from datetime import UTC, datetime

import notification_follow_back_cli as nfb_cli
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger
from xhs.cli_logging import setup_cli_logging
from xhs.errors import XHSError

logger = logging.getLogger(__name__)

_DEFAULT_HOUR_START = 9
_DEFAULT_HOUR_END = 23
_DEFAULT_INTERVAL_MINUTES = 30
_DEFAULT_JITTER_MIN_SEC = 60
_DEFAULT_JITTER_MAX_SEC = 300


def _in_allowed_local_hours(now: datetime, hour_start: int, hour_end: int) -> bool:
    """当地时间的「时」是否在 [hour_start, hour_end]（闭区间）内。"""
    return hour_start <= now.hour <= hour_end


def _scheduled_job(bridge_url: str, jitter_min_sec: int, jitter_max_sec: int) -> None:
    """单次定时任务：随机延迟后连接 Bridge 并回关。"""
    lo, hi = jitter_min_sec, jitter_max_sec
    if hi < lo:
        lo, hi = hi, lo
    delay = random.randint(lo, hi)
    logger.info("定时触发：随机等待 %s 秒（范围 %s–%s）后执行回关", delay, lo, hi)
    time.sleep(float(delay))

    from xhs.bridge import BridgePage

    nfb_cli._ensure_bridge_ready(bridge_url)
    page = BridgePage(bridge_url)

    try:
        result = nfb_cli.run_notification_follow_back(
            page,
            startup_delay_seconds=None,
        )
        logger.info("回关结果: %s", result)
    except XHSError as e:
        logger.error("%s", e)
    except Exception:
        logger.exception("定时回关执行失败")


def main(argv: list[str] | None = None) -> None:
    log_path = setup_cli_logging("notification_follow_back_scheduler")
    logger.info("日志文件: %s", log_path)

    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description=(
            "定时执行通知页回关：每隔固定间隔触发，"
            f"仅当地 hour 在 {_DEFAULT_HOUR_START}–{_DEFAULT_HOUR_END}（默认）内才执行；"
            "每次触发后随机等待再执行（默认间隔 30 分钟，随机 1–5 分钟）"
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
        "--jitter-min-sec",
        type=int,
        default=_DEFAULT_JITTER_MIN_SEC,
        help=f"每次执行前随机等待下限（秒），默认 {_DEFAULT_JITTER_MIN_SEC}",
    )
    parser.add_argument(
        "--jitter-max-sec",
        type=int,
        default=_DEFAULT_JITTER_MAX_SEC,
        help=f"每次执行前随机等待上限（秒），默认 {_DEFAULT_JITTER_MAX_SEC}",
    )
    parser.add_argument(
        "--skip-initial-run",
        action="store_true",
        help="不在启动后立即执行第一次任务（仅按间隔等待首轮）",
    )
    ns = parser.parse_args(argv)

    if not (0 <= ns.hour_start <= 23 and 0 <= ns.hour_end <= 23):
        parser.error("hour-start / hour-end 须在 0–23")
    if ns.hour_start > ns.hour_end:
        parser.error("hour-start 不能大于 hour-end（不支持跨午夜区间）")

    if ns.interval_minutes < 1:
        parser.error("interval-minutes 须 >= 1")

    bridge_url = ns.bridge_url
    jitter_min = ns.jitter_min_sec
    jitter_max = ns.jitter_max_sec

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
        _scheduled_job(bridge_url, jitter_min, jitter_max)

    job_kwargs: dict = {
        "trigger": IntervalTrigger(minutes=ns.interval_minutes),
        "id": "notification_follow_back",
        "max_instances": 1,
        "coalesce": True,
        "replace_existing": True,
    }
    if not ns.skip_initial_run:
        job_kwargs["next_run_time"] = datetime.now(UTC)

    scheduler.add_job(_tick, **job_kwargs)

    logger.info(
        "已启动调度：每 %s 分钟一次；当地 %s:00–%s:00 内执行；"
        "每次执行前随机等待 %s–%s 秒。Ctrl+C 退出。",
        ns.interval_minutes,
        ns.hour_start,
        ns.hour_end,
        min(jitter_min, jitter_max),
        max(jitter_min, jitter_max),
    )

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("调度已停止")


if __name__ == "__main__":
    main()
