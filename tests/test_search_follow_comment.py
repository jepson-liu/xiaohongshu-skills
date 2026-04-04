from __future__ import annotations

import random
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from xhs.errors import NoFeedsError
from xhs.search_follow_comment import (
    build_random_comment,
    pick_feed_from_search_results,
    run_search_follow_comment,
)
from xhs.types import Feed, NoteCard


def _make_feed(feed_id: str) -> Feed:
    return Feed(id=feed_id, xsec_token=f"t_{feed_id}", note_card=NoteCard())


def test_pick_raises_when_empty() -> None:
    with pytest.raises(NoFeedsError):
        pick_feed_from_search_results([])


def test_pick_single_feed() -> None:
    f = _make_feed("1")
    assert pick_feed_from_search_results([f]) is f


def test_pick_only_from_first_two() -> None:
    a, b, c = _make_feed("a"), _make_feed("b"), _make_feed("c")
    for seed in range(200):
        rng = random.Random(seed)
        got = pick_feed_from_search_results([a, b, c], rng=rng)
        assert got in (a, b), f"seed={seed}"


def test_run_search_follow_comment_skips_delay_and_calls_chain() -> None:
    feeds = [_make_feed("n1"), _make_feed("n2"), _make_feed("n3")]
    page = MagicMock()
    action = MagicMock()
    action.to_dict.return_value = {
        "feed_id": "n1",
        "success": True,
        "message": "关注成功",
    }
    chosen = pick_feed_from_search_results(feeds, rng=random.Random(0))

    with (
        patch("xhs.search_follow_comment.search_feeds", return_value=feeds),
        patch("xhs.search_follow_comment.follow_feed", return_value=action) as mock_follow,
        patch("xhs.search_follow_comment.post_comment") as mock_comment,
    ):
        result = run_search_follow_comment(
            page,
            keyword="KW",
            comment="你好",
            startup_delay_seconds=None,
            rng=random.Random(0),
        )
        mock_follow.assert_called_once_with(page, chosen.id, chosen.xsec_token)
        mock_comment.assert_called_once_with(
            page,
            chosen.id,
            chosen.xsec_token,
            "你好",
        )

    assert result["success"] is True
    assert result["comment_sent"] is True
    assert result["comment"] == "你好"
    assert result["keyword"] == "KW"


def test_build_random_comment_joins_two_lines() -> None:
    text = build_random_comment(rng=random.Random(42))
    lines = text.split("\n")
    assert len(lines) == 2
    assert lines[0].startswith("已关注")
    assert lines[1].endswith("。")


def test_run_search_follow_comment_random_comment_uses_same_rng_order() -> None:
    feeds = [_make_feed("n1"), _make_feed("n2"), _make_feed("n3")]
    page = MagicMock()
    action = MagicMock()
    action.to_dict.return_value = {"feed_id": "n1", "success": True, "message": "ok"}

    rng_pre = random.Random(0)
    pick_feed_from_search_results(feeds, rng=rng_pre)
    expected_comment = build_random_comment(rng=rng_pre)

    with (
        patch("xhs.search_follow_comment.search_feeds", return_value=feeds),
        patch("xhs.search_follow_comment.follow_feed", return_value=action),
        patch("xhs.search_follow_comment.post_comment") as mock_comment,
    ):
        run_search_follow_comment(
            page,
            keyword="KW",
            comment=None,
            startup_delay_seconds=None,
            rng=random.Random(0),
        )
    mock_comment.assert_called_once()
    assert mock_comment.call_args[0][3] == expected_comment
