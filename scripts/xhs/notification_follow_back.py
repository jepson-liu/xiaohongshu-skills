"""通知页「新增关注」列表中的一键回关（可多枚）。"""

from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass

from .cdp import Page
from .errors import XHSError
from .human import sleep_random

logger = logging.getLogger(__name__)

NOTIFICATION_URL = "https://www.xiaohongshu.com/notification"

# 安全上限，防止异常情况下死循环
_MAX_FOLLOW_BACK_CLICKS = 10

_NEW_FOLLOWERS_TAB_TEXT = "新增关注"
_FOLLOW_BACK_BUTTON_TEXT = "回关"

_NEW_FOLLOWERS_TAB_JS = json.dumps(_NEW_FOLLOWERS_TAB_TEXT, ensure_ascii=False)
_FOLLOW_BACK_BTN_JS = json.dumps(_FOLLOW_BACK_BUTTON_TEXT, ensure_ascii=False)

_JS_NEW_FOLLOWERS_TAB_CENTER = f"""
        (() => {{
          const list = document.querySelector(
            '.notification-page .reds-tabs-list'
          );
          if (!list) return null;
          for (const item of list.querySelectorAll('.reds-tab-item')) {{
            for (const span of item.querySelectorAll('span')) {{
              if (span.textContent.trim() === {_NEW_FOLLOWERS_TAB_JS}) {{
                span.scrollIntoView({{block: 'center', inline: 'nearest'}});
                const r = span.getBoundingClientRect();
                return {{x: r.left + r.width / 2, y: r.top + r.height / 2}};
              }}
            }}
          }}
          return null;
        }})()
        """

_JS_FIRST_FOLLOW_BACK_CENTER = f"""
        (() => {{
          const root = document.querySelector(
            '.notification-page .tabs-content-container'
          );
          if (!root) return null;
          for (const btn of root.querySelectorAll('button.follow-button')) {{
            const te = btn.querySelector('.reds-button-new-text');
            const raw = (te ? te.textContent : btn.textContent) || '';
            const t = raw.replace(/\\s/g, '');
            if (t === {_FOLLOW_BACK_BTN_JS}) {{
              btn.scrollIntoView({{block: 'center', inline: 'nearest'}});
              const r = btn.getBoundingClientRect();
              return {{x: r.left + r.width / 2, y: r.top + r.height / 2}};
            }}
          }}
          return null;
        }})()
        """


@dataclass
class NotificationFollowBackResult:
    """回关操作汇总。"""

    success: bool
    clicked_count: int
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "success": self.success,
            "clicked_count": self.clicked_count,
            "message": self.message,
        }


def follow_back_new_followers(page: Page) -> NotificationFollowBackResult:
    """打开通知页，切到「新增关注」，依次点击所有「回关」按钮。"""
    logger.info("导航通知页: %s", NOTIFICATION_URL)
    page.navigate(NOTIFICATION_URL)
    page.wait_for_load()
    page.wait_dom_stable()
    sleep_random(800, 1500)

    _click_new_followers_tab(page)
    page.wait_dom_stable()
    sleep_random(500, 1000)

    clicked = _click_all_follow_back_buttons(page)
    msg = f"已完成回关 {clicked} 次" if clicked else "当前没有待回关按钮"
    logger.info("%s", msg)
    return NotificationFollowBackResult(success=True, clicked_count=clicked, message=msg)


def _click_at_viewport_center(page: Page, x: float, y: float) -> None:
    """在视口坐标处模拟点击（与 Page.click_element 一致的抖动策略）。"""
    xj = x + random.uniform(-3, 3)
    yj = y + random.uniform(-3, 3)
    page.mouse_move(xj, yj)
    time.sleep(random.uniform(0.03, 0.08))
    page.mouse_click(xj, yj)


def _click_new_followers_tab(page: Page) -> None:
    """在通知页顶栏点击「新增关注」标签（按文案匹配，不要求当前为 active）。"""
    box = page.evaluate(_JS_NEW_FOLLOWERS_TAB_CENTER)
    if not box:
        raise XHSError("未找到「新增关注」标签，可能页面结构已变更或未在通知页")
    _click_at_viewport_center(page, float(box["x"]), float(box["y"]))
    sleep_random(400, 900)
    logger.info("已切换到「%s」", _NEW_FOLLOWERS_TAB_TEXT)


def _click_all_follow_back_buttons(page: Page) -> int:
    """反复查找并点击第一个「回关」，直到没有为止（适应列表刷新）。"""
    clicked = 0

    while clicked < _MAX_FOLLOW_BACK_CLICKS:
        box = page.evaluate(_JS_FIRST_FOLLOW_BACK_CENTER)
        if not box:
            break
        logger.debug("第 %s 次点击「%s」", clicked + 1, _FOLLOW_BACK_BUTTON_TEXT)
        _click_at_viewport_center(page, float(box["x"]), float(box["y"]))
        clicked += 1
        sleep_random(500, 1000)

    if clicked >= _MAX_FOLLOW_BACK_CLICKS:
        logger.warning("回关次数达到上限 %s，已停止", _MAX_FOLLOW_BACK_CLICKS)

    return clicked
