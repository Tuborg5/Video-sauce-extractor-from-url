"""Tests for video thumbnail URL extraction, download, screenshot fallback, and JSON safety."""

from __future__ import annotations

import json

import pytest

from video_src_extractor.extractor import ExtractionConfig, extract_media_async
from video_src_extractor.formatter import format_json_report
from video_src_extractor.models import ExtractionStatus


@pytest.mark.asyncio
async def test_thumbnail_from_video_poster_and_json_excludes_bytes(fixture_server):
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=0.6,
        capture_thumbnail=True,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/direct-mp4", config=cfg)

    assert res.status == ExtractionStatus.SUCCESS
    assert res.page_title == "Sample Feature Video"
    assert res.thumbnail_url == f"{fixture_server.base_url}/poster.jpg"
    assert res.thumbnail_bytes is not None
    assert res.thumbnail_bytes.startswith(b"\x89PNG\r\n\x1a\n")

    parsed = json.loads(format_json_report(res))
    assert parsed["page_title"] == "Sample Feature Video"
    assert parsed["thumbnail_url"] == f"{fixture_server.base_url}/poster.jpg"
    assert "thumbnail_bytes" not in parsed


@pytest.mark.asyncio
async def test_thumbnail_from_og_image_meta_tag(fixture_server):
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=0.6,
        capture_thumbnail=True,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/og-image-video", config=cfg)

    assert res.status == ExtractionStatus.SUCCESS
    assert res.page_title == "OG Image Demo Video"
    assert res.thumbnail_url == f"{fixture_server.base_url}/thumbs/og.png"
    assert res.thumbnail_bytes is not None
    assert res.thumbnail_bytes.startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.asyncio
async def test_thumbnail_falls_back_to_playwright_element_screenshot(fixture_server):
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=0.6,
        capture_thumbnail=True,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/no-poster-video", config=cfg)

    assert res.status == ExtractionStatus.SUCCESS
    assert res.page_title == "No Poster Video"
    assert res.thumbnail_url is None
    assert res.thumbnail_bytes is not None
    assert res.thumbnail_bytes.startswith(b"\x89PNG\r\n\x1a\n")
