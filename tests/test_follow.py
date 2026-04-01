from __future__ import annotations

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from xhs.follow import _is_followed


def test_is_followed_true_when_text_is_followed() -> None:
    assert _is_followed("已关注")
    assert _is_followed(" 已关注 ")


def test_is_followed_false_for_other_text() -> None:
    assert not _is_followed("关注")
    assert not _is_followed("回关")
    assert not _is_followed("+关注")
