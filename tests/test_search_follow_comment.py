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

from search_follow_comment_cli import build_random_comment, run_search_follow_comment
from xhs.errors import NoFeedsError
from xhs.types import Feed, NoteCard


def _make_feed(feed_id: str) -> Feed:
    return Feed(id=feed_id, xsec_token=f"t_{feed_id}", note_card=NoteCard())


def test_run_search_follow_comment_raises_when_search_raises_no_feeds() -> None:
    page = MagicMock()
    with (
        patch(
            "search_follow_comment_cli.search_follow_comment_feeds",
            side_effect=NoFeedsError(),
        ),
        pytest.raises(NoFeedsError),
    ):
        run_search_follow_comment(page, keyword="KW", startup_delay_seconds=None)


def test_run_search_follow_comment_modal_success_payload() -> None:
    feeds = [_make_feed("n1"), _make_feed("n2")]
    page = MagicMock()

    with patch("search_follow_comment_cli.search_follow_comment_feeds", return_value=feeds) as m:
        result = run_search_follow_comment(
            page,
            keyword="KW",
            comment="你好",
            startup_delay_seconds=None,
            modal_follow_comment_count=2,
            modal_candidate_pool_size=5,
            rng=random.Random(0),
        )
    m.assert_called_once()
    call_kw = m.call_args.kwargs
    assert call_kw["modal_follow_comment_count"] == 2
    assert call_kw["modal_candidate_pool_size"] == 5
    assert call_kw["modal_follow_comment_text"] == "你好"

    assert result["success"] is True
    assert result["keyword"] == "KW"
    assert result["comment"] == "你好"
    assert result["interacted_count"] == 2
    assert len(result["feeds"]) == 2
    assert result["feeds"][0]["id"] == "n1"


def test_build_random_comment_single_line_from_pool() -> None:
    text = build_random_comment(rng=random.Random(42))
    assert "\n" not in text
    assert "愿与看到此消息的您结交朋友" in text


def test_run_search_follow_comment_random_comment_passed_to_search() -> None:
    feeds = [_make_feed("n1")]
    page = MagicMock()
    expected_comment = build_random_comment(rng=random.Random(0))

    with patch("search_follow_comment_cli.search_follow_comment_feeds", return_value=feeds) as m:
        run_search_follow_comment(
            page,
            keyword="KW",
            comment=None,
            startup_delay_seconds=None,
            rng=random.Random(0),
        )
    assert m.call_args.kwargs["modal_follow_comment_text"] == expected_comment
