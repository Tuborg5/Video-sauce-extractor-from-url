"""Strict structured Markdown and JSON formatters for extraction reports."""

from __future__ import annotations

import json
import shlex
from dataclasses import asdict

from .models import ExtractionResult, ExtractionStatus, MediaFormat, MediaSource


def _build_download_commands(src: MediaSource) -> tuple[str, str]:
    """Generate yt-dlp and ffmpeg commands including required headers if any."""
    quoted_url = shlex.quote(src.url)
    yt_parts = ["yt-dlp"]
    ff_header_lines: list[str] = []

    if "Referer" in src.required_headers_dict:
        ref = src.required_headers_dict["Referer"]
        yt_parts.extend(["--referer", shlex.quote(ref)])
        ff_header_lines.append(f"Referer: {ref}")
    if "User-Agent" in src.required_headers_dict:
        ua = src.required_headers_dict["User-Agent"]
        yt_parts.extend(["--user-agent", shlex.quote(ua)])
        ff_header_lines.append(f"User-Agent: {ua}")

    yt_parts.append(quoted_url)
    yt_cmd = " ".join(yt_parts)

    ff_parts = ["ffmpeg"]
    if ff_header_lines:
        raw_headers = "\\r\\n".join(ff_header_lines) + "\\r\\n"
        ff_parts.extend(["-headers", shlex.quote(raw_headers)])
    ff_parts.extend(["-i", quoted_url, "-c", "copy", "output.mp4"])
    ff_cmd = " ".join(ff_parts)

    return yt_cmd, ff_cmd


def format_markdown_report(result: ExtractionResult) -> str:
    """Render an ExtractionResult strictly in the required Markdown report format."""
    lines: list[str] = [
        "### Extraction Summary",
        f"- **Target URL:** `{result.target_url}`",
        f"- **Status:** `{result.status.value}`",
        "",
        "### Detected Media Sources",
    ]

    if not result.sources:
        lines.append("- None")
    else:
        for idx, src in enumerate(result.sources):
            if idx > 0:
                lines.append("")
            lines.append(f"- **Media URL:** `{src.url}`")
            lines.append(f"- **Format / Type:** {src.media_format.value}")
            lines.append(f"- **Resolution / Quality:** {src.resolution}")
            lines.append(f"- **Required Headers:** {src.required_headers}")

    if result.status != ExtractionStatus.SUCCESS:
        lines.append("")
        lines.append("### Troubleshooting / Next Steps")

        if result.status == ExtractionStatus.PARTIAL_STREAM_ONLY:
            stream_types = sorted({s.media_format.value for s in result.sources})
            reason_parts = [
                f"Direct `.mp4` download was unavailable; the site serves segmented adaptive media ({', '.join(stream_types)})."
            ]
            if result.blob_urls_detected:
                reason_parts.append(
                    "The DOM `<video>` element uses a `blob:` URL mask, so the underlying manifest was captured via network traffic."
                )
            lines.append(f"- {' '.join(reason_parts)}")
            primary_stream = result.sources[0]
            yt_cmd, ff_cmd = _build_download_commands(primary_stream)
            if primary_stream.requires_cookies:
                lines.append(
                    "- Note: This stream requires browser session cookies; pass `--cookies-from-browser <browser>` to `yt-dlp`."
                )
            lines.append(f"- Next step (`yt-dlp`): `{yt_cmd}`")
            lines.append(f"- Next step (`ffmpeg`): `{ff_cmd}`")

        elif result.status == ExtractionStatus.FAILED_DRM_PROTECTED:
            if result.drm_signals:
                for sig in result.drm_signals:
                    lines.append(f"- {sig.detail}")
            else:
                lines.append("- The target stream is protected by DRM or requires authenticated access.")
            lines.append(
                "- Extraction stopped in compliance with DRM and authorization boundaries; DRM circumvention is not supported."
            )

        elif result.status == ExtractionStatus.NO_VIDEO_FOUND:
            if result.error:
                lines.append(f"- Extraction could not complete: {result.error}")
            elif result.notes:
                for note in result.notes:
                    lines.append(f"- {note}")
            else:
                lines.append(
                    "- No `<video>`, `<source>`, meta video tags, or media network requests (`.mp4`, `.m3u8`, `.mpd`, `.webm`, `.ts`) were detected."
                )
            lines.append(
                "- Next steps: verify the page plays a public video in a regular browser, or retry with `--headful` and a longer `--wait` duration for delayed players."
            )

    return "\n".join(lines)


def format_json_report(result: ExtractionResult) -> str:
    """Serialize an ExtractionResult as formatted JSON."""
    payload = asdict(result)
    payload.pop("thumbnail_bytes", None)
    payload["status"] = result.status.value
    for src in payload["sources"]:
        if isinstance(src.get("media_format"), MediaFormat):
            src["media_format"] = src["media_format"].value
    return json.dumps(payload, indent=2)
