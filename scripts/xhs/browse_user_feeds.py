"""在用户主页点击笔记打开预览弹窗、停留后点击外侧关闭（浏览行为）。"""

from __future__ import annotations

import logging
import random
import time

from .cdp import Page
from .errors import ElementNotFoundError, NoFeedsError
from .user_profile import get_user_profile

logger = logging.getLogger(__name__)


def _profile_feed_section_selector(index: int) -> str:
    """用户主页「笔记」网格中单篇卡片，与 DOM 顺序一致（index 0 为第一篇）。"""
    return f"#userPostedFeeds > section:nth-child({index + 1}) > div > a > img"


def _open_profile_feed_preview(page: Page, list_index: int) -> None:
    """点击列表项打开站内预览弹窗（非整页详情）。"""
    sel = _profile_feed_section_selector(list_index)
    page.wait_for_element(sel, timeout=30.0)
    time.sleep(random.uniform(0.1, 1))
    page.click_element(sel)
    page.wait_dom_stable(timeout=5.0, interval=0.2)


def _close_feed_preview_click_outside(page: Page) -> None:
    page.click_element("body > div.note-detail-mask > div.close-circle > div")


def _dwell_range_seconds(
    dwell_seconds: float,
    dwell_seconds_min: float | None,
    dwell_seconds_max: float | None,
) -> tuple[float, float]:
    """单次停留的随机区间（秒）。未指定 min/max 时取 dwell_seconds 的约 ±25% 抖动。"""
    if dwell_seconds_min is not None and dwell_seconds_max is not None:
        if dwell_seconds_min < 0 or dwell_seconds_max < 0:
            raise ValueError("停留秒数不能为负数")
        if dwell_seconds_min > dwell_seconds_max:
            raise ValueError("dwell_seconds_min 不能大于 dwell_seconds_max")
        return dwell_seconds_min, dwell_seconds_max
    if dwell_seconds_min is not None or dwell_seconds_max is not None:
        raise ValueError("dwell_seconds_min 与 dwell_seconds_max 需同时指定或同时省略")
    lo = max(0.0, dwell_seconds * 0.75)
    hi = max(lo, dwell_seconds * 1.25)
    return lo, hi


def browse_user_profile_feeds(
    page: Page,
    user_id: str,
    profile_xsec_token: str,
    *,
    max_posts: int = 2,
    count: int | None = None,
    dwell_seconds: float = 5.0,
    dwell_seconds_min: float | None = None,
    dwell_seconds_max: float | None = None,
    open_rounds: int = 1,
    rest_seconds_min: float = 3.0,
    rest_seconds_max: float = 10.0,
) -> dict:
    """拉取用户主页（同 get_user_profile），截取前 max_posts 条有 ID 的笔记。

    依次处理每篇：在用户主页上点击笔记卡片打开预览弹窗（open_rounds），每次在随机停留区间内 sleep，
    再在弹窗外点击关闭；多轮时随机休息后再点同一卡片（最后一轮停留后同样关闭弹窗）。

    Args:
        page: Bridge/CDP 页面。
        user_id: 用户 ID。
        profile_xsec_token: 主页 URL 用 xsec_token（可为空，见 urls.make_user_profile_url）。
        max_posts: 从主页列表截取前几条作为候选。
        count: 实际浏览篇数；默认浏览全部候选。大于候选数时以候选数为准。
        dwell_seconds: 停留基准秒数；未指定 min/max 时在约 [0.75×, 1.25×] 间随机。
        dwell_seconds_min: 与 max 同时指定时，每次停留 uniform(min, max)。
        dwell_seconds_max: 见上。
        open_rounds: 每篇笔记重复打开预览弹窗的次数。
        rest_seconds_min: 两轮打开之间的随机休息下限（秒），仅当 open_rounds > 1 时生效。
        rest_seconds_max: 两轮打开之间的随机休息上限（秒）。

    Returns:
        结构化结果 dict，供 CLI JSON 输出。
    """
    if max_posts < 1:
        raise ValueError("max_posts 至少为 1")
    if dwell_seconds < 0:
        raise ValueError("dwell_seconds 不能为负数")
    dwell_lo, dwell_hi = _dwell_range_seconds(dwell_seconds, dwell_seconds_min, dwell_seconds_max)
    if count is not None and count < 1:
        raise ValueError("count 至少为 1")
    if open_rounds < 1:
        raise ValueError("open_rounds 至少为 1")
    if rest_seconds_min < 0 or rest_seconds_max < 0:
        raise ValueError("休息秒数不能为负数")
    if rest_seconds_min > rest_seconds_max:
        raise ValueError("rest_seconds_min 不能大于 rest_seconds_max")

    profile = get_user_profile(page, user_id, profile_xsec_token)
    feeds = [f for f in profile.feeds if f.id][:max_posts]
    if not feeds:
        raise NoFeedsError()

    limit = len(feeds) if count is None else min(count, len(feeds))
    to_browse = feeds[:limit]

    browsed: list[dict] = []
    for i, feed in enumerate(to_browse):
        logger.info("浏览第 %d/%d 篇: %s", i + 1, len(to_browse), feed.id)
        for r in range(open_rounds):
            logger.info("  第 %d/%d 次打开预览", r + 1, open_rounds)
            _open_profile_feed_preview(page, i)
            stay = random.uniform(dwell_lo, dwell_hi)
            logger.info("  本次随机停留 %.2f 秒 (区间 %.2f–%.2f)", stay, dwell_lo, dwell_hi)
            time.sleep(stay)
            _close_feed_preview_click_outside(page)
            if r < open_rounds - 1:
                rest = random.uniform(rest_seconds_min, rest_seconds_max)
                logger.info("  关闭预览，随机休息 %.1f 秒后再打开", rest)
                time.sleep(rest)
        browsed.append(
            {
                "feedId": feed.id,
                "xsecToken": feed.xsec_token,
                "title": feed.note_card.display_title,
                "openRounds": open_rounds,
            }
        )

    return {
        "success": True,
        "userId": user_id,
        "maxPosts": max_posts,
        "dwellSeconds": dwell_seconds,
        "dwellSecondsMin": dwell_lo,
        "dwellSecondsMax": dwell_hi,
        "openRounds": open_rounds,
        "restSecondsMin": rest_seconds_min,
        "restSecondsMax": rest_seconds_max,
        "browsed": browsed,
        "count": len(browsed),
    }
