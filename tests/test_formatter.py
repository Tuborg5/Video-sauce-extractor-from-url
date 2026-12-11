"""Unit tests for Markdown and JSON report formatting."""

import json

from video_src_extractor.formatter import format_json_report, format_markdown_report
from video_src_extractor.models import (
    DrmSignal,
    ExtractionResult,
    ExtractionStatus,
    MediaFormat,
    MediaSource,
)


def test_markdown_success_omits_troubleshooting_section():
    res = ExtractionResult(
        target_url="https://example.com/watch",
        status=ExtractionStatus.SUCCESS,
        sources=[
            MediaSource(
                url="https://cdn.example.com/video.mp4",
                media_format=MediaFormat.DIRECT_MP4,
                resolution="1080p (1920x1080)",
                required_headers="None",
            )
        ],
    )
    md = format_markdown_report(res)
    assert "### Extraction Summary" in md
    assert "- **Target URL:** `https://example.com/watch`" in md
    assert "- **Status:** `Success`" in md
    assert "### Detected Media Sources" in md
    assert "- **Media URL:** `https://cdn.example.com/video.mp4`" in md
    assert "- **Format / Type:** Direct MP4" in md
    assert "- **Resolution / Quality:** 1080p (1920x1080)" in md
    assert "- **Required Headers:** None" in md
    assert "### Troubleshooting / Next Steps" not in md


def test_markdown_partial_stream_includes_ytdlp_and_ffmpeg_with_headers():
    res = ExtractionResult(
        target_url="https://example.com/stream",
        status=ExtractionStatus.PARTIAL_STREAM_ONLY,
        blob_urls_detected=["blob:https://example.com/1234"],
        sources=[
            MediaSource(
                url="https://cdn.example.com/master.m3u8?token=abc",
                media_format=MediaFormat.HLS,
                resolution="Up to 1080p (1920x1080)",
                required_headers="Requires Referer: https://example.com/stream",
                required_headers_dict={"Referer": "https://example.com/stream"},
                is_stream=True,
            )
        ],
    )
    md = format_markdown_report(res)
    assert "- **Status:** `Partial (Stream Only)`" in md
    assert "### Troubleshooting / Next Steps" in md
    assert "blob:" in md
    assert "yt-dlp --referer https://example.com/stream" in md
    assert "ffmpeg -headers" in md


def test_markdown_drm_and_json_report():
    res = ExtractionResult(
        target_url="https://example.com/drm",
        status=ExtractionStatus.FAILED_DRM_PROTECTED,
        drm_signals=[DrmSignal(kind="eme", detail="Browser EME requested Widevine.")],
    )
    md = format_markdown_report(res)
    assert "- **Status:** `Failed (DRM/Protected)`" in md
    assert "- None" in md
    assert "### Troubleshooting / Next Steps" in md
    assert "Widevine" in md

    parsed = json.loads(format_json_report(res))
    assert parsed["status"] == "Failed (DRM/Protected)"
    assert parsed["drm_signals"][0]["kind"] == "eme"
