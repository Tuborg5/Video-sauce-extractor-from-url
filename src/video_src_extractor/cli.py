"""Command-line interface for video-src-extractor."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .extractor import ExtractionConfig, extract_media
from .formatter import format_json_report, format_markdown_report
from .models import ExtractionStatus


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video-src-extractor",
        description=(
            "Inspect a target webpage in headless Chromium to extract underlying video URLs "
            "(.mp4, .webm, .mov) and streaming manifests (.m3u8, .mpd)."
        ),
    )
    parser.add_argument(
        "url",
        nargs="?",
        help="Target webpage URL to scan. If omitted, prompts interactively.",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Run an interactive prompt loop to scan multiple URLs.",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch the PyQt6 desktop graphical interface.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Page navigation and HTTP probe timeout in seconds (default: 30.0).",
    )
    parser.add_argument(
        "--wait",
        type=float,
        default=4.0,
        help="Seconds to wait after playback trigger clicks (default: 4.0).",
    )
    parser.add_argument(
        "--headful",
        action="store_true",
        help="Launch Chromium with a visible browser window instead of headless mode.",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Skip external HTTP probing for header/size verification.",
    )
    parser.add_argument(
        "--allow-private-networks",
        action="store_true",
        help="Allow scanning localhost/private network addresses (disabled by default for SSRF protection).",
    )
    parser.add_argument(
        "--no-block-ads",
        action="store_true",
        help="Disable route-level blocking of ad networks, trackers, and non-essential assets.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Write the formatted report to this file path in addition to stdout.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose diagnostic logging to stderr.",
    )
    return parser


def _render(result, fmt: str) -> str:
    if fmt == "json":
        return format_json_report(result)
    return format_markdown_report(result)


def _exit_code_for_result(result) -> int:
    if result.error:
        return 1
    if result.status in (ExtractionStatus.SUCCESS, ExtractionStatus.PARTIAL_STREAM_ONLY):
        return 0
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.gui:
        from .gui import launch_gui

        return launch_gui(initial_url=args.url)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
        stream=sys.stderr,
    )

    config = ExtractionConfig(
        timeout_seconds=args.timeout,
        interaction_wait_seconds=args.wait,
        headless=not args.headful,
        verify_urls=not args.no_verify,
        allow_private_networks=args.allow_private_networks,
        block_ads=not args.no_block_ads,
    )

    if args.interactive:
        while True:
            try:
                raw = input("Enter target URL to scan (or 'q' to quit): ").strip()
            except EOFError:
                break
            if not raw or raw.lower() in ("q", "quit", "exit"):
                break
            result = extract_media(raw, config=config)
            rendered = _render(result, args.format)
            print(rendered)
            print()
            if args.output:
                args.output.write_text(rendered + "\n", encoding="utf-8")
        return 0

    target_url = args.url
    if not target_url:
        try:
            target_url = input("Enter target URL to scan: ").strip()
        except EOFError:
            print("Error: No URL provided.", file=sys.stderr)
            return 1

    if not target_url:
        print("Error: No URL provided.", file=sys.stderr)
        return 1

    result = extract_media(target_url, config=config)
    rendered = _render(result, args.format)
    print(rendered)

    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")

    return _exit_code_for_result(result)
