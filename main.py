"""CLI entrypoint for Rebirth of Nalanda automated Shorts pipeline."""

from __future__ import annotations

import argparse
import logging
import shutil
import sys

from config.settings import load_settings
from pipeline.runner import PipelineRunner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rebirth-of-nalanda",
        description="Automated Hindi YouTube Shorts generation and publishing system.",
    )
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="Verify configuration, FFmpeg availability, and exit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate Short locally and run QA without uploading to YouTube.",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Generate Short, run QA, and upload to YouTube.",
    )
    parser.add_argument(
        "--privacy",
        choices=["private", "unlisted", "public"],
        default=None,
        help="Override YouTube upload privacy status (defaults to YOUTUBE_PRIVACY_STATUS).",
    )
    parser.add_argument(
        "--topic-slug",
        default=None,
        help="Optional topic slug override from TOPIC_CATALOG.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_settings()

    logging.basicConfig(
        level=getattr(logging, settings.env.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.check_env:
        ffmpeg_ok = bool(shutil.which(settings.env.ffmpeg_bin))
        ffprobe_ok = bool(shutil.which(settings.env.ffprobe_bin))
        print(
            f"Rebirth of Nalanda ready | ffmpeg={ffmpeg_ok} | ffprobe={ffprobe_ok} | "
            f"gemini_key_set={bool(settings.env.gemini_api_key)} | "
            f"youtube_oauth_set={bool(settings.env.youtube_refresh_token)} | "
            f"privacy={settings.env.youtube_privacy_status}"
        )
        return 0 if (ffmpeg_ok and ffprobe_ok) else 1

    if not args.dry_run and not args.publish:
        parser.print_help()
        return 0

    runner = PipelineRunner(settings)
    result = runner.run(
        dry_run=not args.publish,
        privacy_status=args.privacy,
        topic_slug=args.topic_slug,
    )
    if result.skipped_duplicate_today:
        print(f"Skipped: already published for IST date {result.ist_date}.")
        return 0

    print(
        f"Completed Short: slug={result.topic_slug} | duration={result.qa_report.duration_seconds:.2f}s | "
        f"qa_passed={result.qa_report.passed} | video={result.video_path}"
    )
    if result.upload_result:
        print(
            f"Uploaded to YouTube: id={result.upload_result.video_id} | "
            f"privacy={result.upload_result.privacy_status} | url={result.upload_result.url}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
