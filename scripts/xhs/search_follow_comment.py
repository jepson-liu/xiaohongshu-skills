"""搜索 Feeds（供搜索 → 关注帖子作者 → 评论 流程使用），对应 Go xiaohongshu/search.go。"""

from __future__ import annotations

import json
import logging
import random
import time

from .cdp import Page
from .errors import ElementNotFoundError, NoFeedsError
from .follow import _is_followed
from .human import sleep_between_feed_attempts, sleep_random
from .selectors import FILTER_BUTTON, FILTER_PANEL, SEARCH_FILTER_TRIGGER
from .types import Feed, FilterOption
from .urls import make_search_url

logger = logging.getLogger(__name__)

# 搜索结果列表卡片封面（优先带 .mask，与首屏 DOM 一致；否则回退宽匹配）
_SEARCH_RESULT_COVER_MASK = ".search-layout__main .feeds-container section a.cover.mask"
_SEARCH_RESULT_COVER = ".search-layout__main .feeds-container section a.cover"

# 笔记预览弹窗（#noteContainer）内：关注、评论、关闭（相对 body 下 mask 的关闭区）
_MODAL_FOLLOW_BUTTON = (
    "#noteContainer .author-container .note-detail-follow-btn button.follow-button"
)
_MODAL_COMMENT_TRIGGER = (
    "#noteContainer .interactions.engage-bar div.input-box div.content-edit span"
)
_MODAL_COMMENT_FIELD = (
    "#noteContainer .interactions.engage-bar div.input-box div.content-edit p.content-input"
)
_MODAL_COMMENT_SUBMIT = "#noteContainer .interactions.engage-bar div.bottom button.submit"
_MODAL_CLOSE_INNER = ".note-detail-mask .close-circle > div"
_MODAL_CLOSE = ".note-detail-mask .close-circle"
_MODAL_MASK = ".note-detail-mask"

# 筛选选项映射表：{筛选组索引: [(标签索引, 文本), ...]}
_FILTER_OPTIONS: dict[int, list[tuple[int, str]]] = {
    1: [(1, "综合"), (2, "最新"), (3, "最多点赞"), (4, "最多评论"), (5, "最多收藏")],
    2: [(1, "不限"), (2, "视频"), (3, "图文")],
    3: [(1, "不限"), (2, "一天内"), (3, "一周内"), (4, "半年内")],
    4: [(1, "不限"), (2, "已看过"), (3, "未看过"), (4, "已关注")],
    5: [(1, "不限"), (2, "同城"), (3, "附近")],
}

# 从 __INITIAL_STATE__ 提取搜索结果的 JS
_EXTRACT_SEARCH_JS = """
(() => {
    if (window.__INITIAL_STATE__ &&
        window.__INITIAL_STATE__.search &&
        window.__INITIAL_STATE__.search.feeds) {
        const feeds = window.__INITIAL_STATE__.search.feeds;
        const feedsData = feeds.value !== undefined ? feeds.value : feeds._value;
        if (feedsData) {
            return JSON.stringify(feedsData);
        }
    }
    return "";
})()
"""


def _find_internal_option(group_index: int, text: str) -> tuple[int, int]:
    """查找内部筛选选项索引。

    Returns:
        (filters_index, tags_index)

    Raises:
        ValueError: 未找到匹配的选项。
    """
    options = _FILTER_OPTIONS.get(group_index)
    if not options:
        raise ValueError(f"筛选组 {group_index} 不存在")

    for tags_index, option_text in options:
        if option_text == text:
            return group_index, tags_index

    valid = [t for _, t in options]
    raise ValueError(f"在筛选组 {group_index} 中未找到 '{text}'，有效值: {valid}")


def _convert_filters(filter_opt: FilterOption) -> list[tuple[int, int]]:
    """将 FilterOption 转换为内部 (filters_index, tags_index) 列表。"""
    result: list[tuple[int, int]] = []

    if filter_opt.sort_by:
        result.append(_find_internal_option(1, filter_opt.sort_by))
    if filter_opt.note_type:
        result.append(_find_internal_option(2, filter_opt.note_type))
    if filter_opt.publish_time:
        result.append(_find_internal_option(3, filter_opt.publish_time))
    if filter_opt.search_scope:
        result.append(_find_internal_option(4, filter_opt.search_scope))
    if filter_opt.location:
        result.append(_find_internal_option(5, filter_opt.location))

    return result


def _pick_cover_selector(page: Page) -> str | None:
    """返回当前页可用的搜索结果封面选择器。"""
    if page.get_elements_count(_SEARCH_RESULT_COVER_MASK) > 0:
        return _SEARCH_RESULT_COVER_MASK
    if page.get_elements_count(_SEARCH_RESULT_COVER) > 0:
        return _SEARCH_RESULT_COVER
    return None

def _profile_feed_section_selector(index: int) -> str:
    """用户主页「笔记」网格中单篇卡片，与 DOM 顺序一致（index 0 为第一篇）。"""
    return f"#global > div.main-container > div.with-side-bar.main-content > div > div > div.search-layout__main > div.feeds-container > section:nth-child({index+1}) > div > a.cover.mask.ld"

def _click_nth_cover(page: Page, selector: str, index: int) -> bool:
    """将第 index 个封面滚入视口并在其中心模拟点击（与 Bridge / CDP 均兼容）。"""
    """用户主页「笔记」网格中单篇卡片，与 DOM 顺序一致（index 0 为第一篇）。"""
    sel = _profile_feed_section_selector(index)
    page.wait_for_element(sel, timeout=30.0)
    page.click_element(sel)
    page.wait_dom_stable(timeout=5.0, interval=0.2)
    return  True


def _modal_follow_button_text(page: Page) -> str:
    """弹窗内关注按钮文案。"""
    expr = """
    (() => {
        const btn = document.querySelector(
            "#noteContainer .author-container .note-detail-follow-btn button",
        );
        if (!btn) return "";
        const textEl = btn.querySelector("span.reds-button-new-text");
        const txt = (textEl ? textEl.textContent : btn.textContent) || "";
        return txt.trim();
    })()
    """
    return str(page.evaluate(expr) or "").strip()


def _try_close_note_modal(page: Page) -> None:
    """关闭笔记预览弹窗。"""
    for sel in (_MODAL_CLOSE_INNER, _MODAL_CLOSE):
        if page.has_element(sel):
            page.click_element(sel)
            sleep_random(300, 600)
            break
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline and page.has_element(_MODAL_MASK):
        sleep_random(100, 200)


def _random_indices_from_pool(
    pool_size: int,
    feed_count: int,
    n: int,
    rng: random.Random,
) -> list[int]:
    """从前 min(pool_size, feed_count) 篇中随机取最多 n 个下标（顺序已打乱）。"""
    cap = min(pool_size, feed_count)
    if cap <= 0 or n <= 0:
        return []
    k = min(n, cap)
    idxs = list(range(cap))
    rng.shuffle(idxs)
    return idxs[:k]


def _modal_follow_and_comment_on_search_page(
    page: Page,
    *,
    count: int,
    comment_text: str,
    candidate_pool_size: int,
    feed_count: int,
    rng: random.Random,
) -> list[int]:
    """在搜索页对随机选中的笔记打开弹窗：关注（已关注则跳过）→ 评论 → 关闭。

    Returns:
        关注与评论流程均完成的笔记在搜索结果中的下标（0 起），顺序为实际处理顺序。
    """
    succeeded: list[int] = []
    cover_sel = _pick_cover_selector(page)
    if not cover_sel:
        logger.warning("未找到搜索结果封面链接，跳过弹窗内关注/评论")
        return succeeded

    indices = _random_indices_from_pool(candidate_pool_size, feed_count, count, rng)
    if not indices:
        return succeeded

    logger.info(
        "将在前 %s 条结果中随机处理 %s 篇（下标，0 起）: %s",
        min(candidate_pool_size, feed_count),
        len(indices),
        indices,
    )

    for idx in indices:
        sleep_random(400, 900)
        if not _click_nth_cover(page, cover_sel, idx):
            logger.warning("点击搜索结果第 %s 个封面失败", idx)
            sleep_between_feed_attempts(rng=rng)
            continue

        sleep_random(500, 1000)
        try:
            page.wait_for_element("#noteContainer", timeout=15.0)
        except ElementNotFoundError:
            logger.warning("打开笔记弹窗超时（第 %s 条）", idx)
            _try_close_note_modal(page)
            sleep_between_feed_attempts(rng=rng)
            continue

        sleep_random(500, 900)
        label = _modal_follow_button_text(page)
        if not label:
            logger.warning("弹窗内未找到关注按钮（第 %s 条）", idx)
            _try_close_note_modal(page)
            sleep_between_feed_attempts(rng=rng)
            continue

        follow_ok = False
        if _is_followed(label):
            logger.info("第 %s 条笔记作者已关注，跳过点击关注", idx)
            follow_ok = True
            sleep_random(250, 600)
        else:
            try:
                page.click_element(_MODAL_FOLLOW_BUTTON)
                follow_ok = True
                sleep_random(900, 1800)
            except Exception:
                logger.exception("点击关注失败（第 %s 条）", idx)

        comment_sent = False
        if page.has_element(_MODAL_COMMENT_TRIGGER):
            try:
                page.click_element(_MODAL_COMMENT_TRIGGER)
                sleep_random(400, 800)
                page.wait_for_element(_MODAL_COMMENT_FIELD, timeout=6.0)
                page.input_content_editable(_MODAL_COMMENT_FIELD, comment_text)
                sleep_random(1000, 3000)
                page.click_element(_MODAL_COMMENT_SUBMIT)
                sleep_random(800, 1500)
                comment_sent = True
            except Exception:
                logger.exception("发送评论失败（第 %s 条）", idx)
        else:
            logger.warning("未找到评论入口 .input-box（第 %s 条）", idx)

        if follow_ok and comment_sent:
            succeeded.append(idx)
            logger.info("第 %s 条笔记已完成弹窗内关注与评论", idx)

        _try_close_note_modal(page)
        page.wait_dom_stable(timeout=5.0, interval=0.25)
        sleep_between_feed_attempts(rng=rng)

    return succeeded


def search_follow_comment_feeds(
    page: Page,
    keyword: str,
    filter_option: FilterOption | None = None,
    *,
    modal_follow_comment_count: int | None = None,
    modal_follow_comment_text: str = "比心💗💗💗",
    modal_candidate_pool_size: int = 5,
    rng: random.Random | None = None,
) -> list[Feed]:
    """搜索笔记列表，供后续关注帖子作者、评论帖子等步骤使用。

    Args:
        page: CDP 页面对象。
        keyword: 搜索关键词。
        filter_option: 可选筛选条件。
        modal_follow_comment_count: 若指定且 > 0，在搜索页从前 modal_candidate_pool_size 条中随机
            选若干篇打开弹窗：关注（已关注则跳过）并发表评论（正文见 modal_follow_comment_text）。
            此时返回值仅为**本流程中关注与评论均成功**的笔记（按处理顺序），而非全部搜索结果。
        modal_follow_comment_text: 弹窗内评论正文。
        modal_candidate_pool_size: 随机池大小（默认从前 5 条中选）。
        rng: 随机数发生器（可测）。

    Raises:
        NoFeedsError: 没有捕获到搜索结果。
        ValueError: 筛选选项无效。
    """
    search_url = make_search_url(keyword)
    page.navigate(search_url)
    page.wait_for_load()
    page.wait_dom_stable()

    # 等待 __INITIAL_STATE__ 初始化
    _wait_for_initial_state(page)

    # 应用筛选条件
    if filter_option:
        internal_filters = _convert_filters(filter_option)
        if internal_filters:
            _apply_filters(page, internal_filters)

    # 提取搜索结果
    result = page.evaluate(_EXTRACT_SEARCH_JS)
    if not result:
        raise NoFeedsError()

    feeds_data = json.loads(result)
    if not feeds_data:
        raise NoFeedsError()

    all_feeds = [Feed.from_dict(f) for f in feeds_data]

    if modal_follow_comment_count is not None and modal_follow_comment_count > 0:
        if modal_candidate_pool_size < 1:
            raise ValueError("modal_candidate_pool_size 须 >= 1")
        r = rng if rng is not None else random.Random()
        done_indices = _modal_follow_and_comment_on_search_page(
            page,
            count=modal_follow_comment_count,
            comment_text=modal_follow_comment_text,
            candidate_pool_size=modal_candidate_pool_size,
            feed_count=len(feeds_data),
            rng=r,
        )
        return [all_feeds[i] for i in done_indices if i < len(all_feeds)]

    return all_feeds


def _wait_for_initial_state(page: Page, timeout: float = 10.0) -> None:
    """等待 __INITIAL_STATE__ 就绪。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ready = page.evaluate("window.__INITIAL_STATE__ !== undefined")
        if ready:
            return
        time.sleep(0.5)
    logger.warning("等待 __INITIAL_STATE__ 超时")


def _ensure_filter_panel_open(page: Page) -> None:
    """展开搜索页筛选面板。

    站点常依赖 mouseenter / 真实指针轨迹；扩展里纯 mouseover 可能不够。
    优先悬停搜索结果顶栏触发器，超时再点击同一元素兜底。
    """
    triggers = [SEARCH_FILTER_TRIGGER, FILTER_BUTTON]
    trigger: str | None = next((t for t in triggers if page.has_element(t)), None)
    if not trigger:
        logger.warning("未找到筛选触发器（.search-layout__top .filter 或 div.filter）")
        return

    page.hover_element(trigger)
    deadline = time.monotonic() + 2.5
    while time.monotonic() < deadline:
        if page.has_element(FILTER_PANEL):
            return
        sleep_random(80, 150)

    page.click_element(trigger)
    deadline = time.monotonic() + 2.5
    while time.monotonic() < deadline:
        if page.has_element(FILTER_PANEL):
            return
        sleep_random(80, 150)

    logger.warning("悬停与点击后仍未检测到 %s，后续筛选项点击可能失败", FILTER_PANEL)

def _ensure_filter_panel_close(page: Page) -> None:
    page.mouse_move(1, 1)

def _apply_filters(page: Page, filters: list[tuple[int, int]]) -> None:
    """应用筛选条件。"""
    _ensure_filter_panel_open(page)
    # 点击各筛选项
    for filters_index, tags_index in filters:
        selector = (
            f"div.filter-panel div.filters:nth-child({filters_index}) "
            f"div.tags:nth-child({tags_index})"
        )
        page.click_element(selector)
        sleep_random(300, 600)

    # 等待页面更新
    page.wait_dom_stable()
    _wait_for_initial_state(page)
    _ensure_filter_panel_close(page)
