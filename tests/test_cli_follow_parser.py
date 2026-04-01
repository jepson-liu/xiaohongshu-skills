from __future__ import annotations

import importlib.util
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CLI_PATH = PROJECT_ROOT / "scripts" / "cli.py"


def _load_cli_module():
    spec = importlib.util.spec_from_file_location("xhs_cli_for_test", CLI_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_follow_feed_parser_default_action() -> None:
    cli = _load_cli_module()
    parser = cli.build_parser()
    args = parser.parse_args(
        ["follow-feed", "--feed-id", "67abc1234def567890123456", "--xsec-token", "token"]
    )
    assert args.command == "follow-feed"
    assert args.unfollow is False


def test_follow_feed_parser_unfollow_flag() -> None:
    cli = _load_cli_module()
    parser = cli.build_parser()
    args = parser.parse_args(
        [
            "follow-feed",
            "--feed-id",
            "67abc1234def567890123456",
            "--xsec-token",
            "token",
            "--unfollow",
        ]
    )
    assert args.command == "follow-feed"
    assert args.unfollow is True
