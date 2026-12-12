"""Strict structured Markdown and JSON formatters for extraction reports."""

from __future__ import annotations

import json
import shlex
import sys
from dataclasses import asdict

from .models import ExtractionResult, ExtractionStatus, MediaFormat, MediaSource


def _strip_control_chars(value: str) -> str:
    """Remove ASCII control characters (including CR/LF/NUL) from a string."""
    return "".join(c for c in value if ord(c) >= 0x20 and ord(c) != 0x7F)


def _sanitize_header_value(value: str) -> str:
    """Strip CR/LF and other control characters to prevent HTTP header injection."""
    return _strip_control_chars(value).strip()


def _quote_shell_arg(value: str, *, platform: str | None = None) -> str:
    """Quote a shell argument safely for POSIX shells or Windows cmd.exe."""
    cleaned = _strip_control_chars(value)
    target_platform = platform if platform is not None else sys.platform
    if target_platform == "win32":
        escaped = cleaned.replace("%", "%%").replace('"', '\\"')
        return f'"{escaped}"'
    return shlex.quote(cleaned)


def _build_download_commands(
    src: MediaSource,
    *,
    platform: str | None = None,
) -> tuple[str, str]:
    """Generate yt-dlp and ffmpeg commands including required headers if any."""
    clean_url = _strip_control_chars(src.url).strip()
    quoted_url = _quote_shell_arg(clean_url, platform=platform)
    yt_parts = ["yt-dlp"]
    ff_header_lines: list[str] = []

    if "Referer" in src.required_headers_dict:
        ref = _sanitize_header_value(src.required_headers_dict["Referer"])
        if ref:
            yt_parts.extend(["--referer", _quote_shell_arg(ref, platform=platform)])
            ff_header_lines.append(f"Referer: {ref}")
    if "User-Agent" in src.required_headers_dict:
        ua = _sanitize_header_value(src.required_headers_dict["User-Agent"])
        if ua:
            yt_parts.extend(["--user-agent", _quote_shell_arg(ua, platform=platform)])
            ff_header_lines.append(f"User-Agent: {ua}")

    yt_parts.extend(["--", quoted_url])
    yt_cmd = " ".join(yt_parts)

    ff_parts = ["ffmpeg"]
    if ff_header_lines:
        raw_headers = "\\r\\n".join(ff_header_lines) + "\\r\\n"
        ff_parts.extend(["-headers", _quote_shell_arg(raw_headers, platform=platform)])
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
