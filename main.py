"""CLI entrypoint for Rebirth of Nalanda automated Shorts pipeline."""

from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rebirth-of-nalanda",
        description="Automated Hindi YouTube Shorts generation and publishing system.",
    )
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="Verify environment setup and exit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate video locally without uploading to YouTube.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.check_env:
        print("Rebirth of Nalanda scaffold initialized. Pipeline implementation pending.")
        return 0
    print("Pipeline modules not yet implemented. Run with --check-env for scaffold check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
