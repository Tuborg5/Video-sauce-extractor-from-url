"""End-to-end Playwright extraction and CLI tests against local multi-port fixtures."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from video_src_extractor.extractor import ExtractionConfig, extract_media_async
from video_src_extractor.models import ExtractionStatus, MediaFormat

_TEST_CFG = ExtractionConfig(
    timeout_seconds=15.0,
    interaction_wait_seconds=0.8,
    headless=True,
    allow_private_networks=True,
)


@pytest.mark.asyncio
async def test_e2e_direct_mp4(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/direct-mp4", config=_TEST_CFG)
    assert res.status == ExtractionStatus.SUCCESS
    assert len(res.sources) == 1
    src = res.sources[0]
    assert src.url == f"{fixture_server.base_url}/media/main_720p.mp4"
    assert src.media_format == MediaFormat.DIRECT_MP4
    assert "720p" in src.resolution
    assert src.required_headers == "None"


@pytest.mark.asyncio
async def test_e2e_meta_tags(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/meta-tags", config=_TEST_CFG)
    assert res.status == ExtractionStatus.SUCCESS
    assert len(res.sources) == 1
    src = res.sources[0]
    assert src.url == f"{fixture_server.base_url}/media/og_video_1080p.mp4"
    assert "1080p" in src.resolution


@pytest.mark.asyncio
async def test_e2e_lazy_hls_with_blob_mask_and_play_click(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/lazy-hls", config=_TEST_CFG)
    assert res.status == ExtractionStatus.PARTIAL_STREAM_ONLY
    assert len(res.blob_urls_detected) == 1
    assert res.blob_urls_detected[0].startswith("blob:")
    assert len(res.sources) == 1
    src = res.sources[0]
    assert src.url == f"{fixture_server.base_url}/streams/master.m3u8"
    assert src.media_format == MediaFormat.HLS
    assert "1080p" in src.resolution


@pytest.mark.asyncio
async def test_e2e_dash_stream(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/dash-stream", config=_TEST_CFG)
    assert res.status == ExtractionStatus.PARTIAL_STREAM_ONLY
    assert len(res.sources) == 1
    src = res.sources[0]
    assert src.url == f"{fixture_server.base_url}/streams/manifest.mpd"
    assert src.media_format == MediaFormat.DASH
    assert "1080p" in src.resolution


@pytest.mark.asyncio
async def test_e2e_cross_origin_iframe(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/cross-origin-iframe", config=_TEST_CFG)
    assert res.status == ExtractionStatus.SUCCESS
    assert len(res.sources) == 1
    src = res.sources[0]
    assert src.url == f"{fixture_server.secondary_url}/media/iframe_video.mp4"
    assert src.media_format == MediaFormat.DIRECT_MP4


@pytest.mark.asyncio
async def test_e2e_referer_protected_preserves_signed_query(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/referer-protected", config=_TEST_CFG)
    assert res.status == ExtractionStatus.SUCCESS
    assert len(res.sources) == 1
    src = res.sources[0]
    assert src.url == f"{fixture_server.base_url}/protected/video.mp4?token=sig_abc123&exp=9999999999"
    assert src.required_headers == f"Requires Referer: {fixture_server.base_url}/referer-protected"


@pytest.mark.asyncio
async def test_e2e_filters_ads_and_small_loop_keeping_primary(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/ad-and-loop", config=_TEST_CFG)
    assert res.status == ExtractionStatus.SUCCESS
    urls = [s.url for s in res.sources]
    assert urls == [f"{fixture_server.base_url}/media/main_720p.mp4"]


@pytest.mark.asyncio
async def test_e2e_small_video_fallback(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/small-only", config=_TEST_CFG)
    assert res.status == ExtractionStatus.SUCCESS
    assert len(res.sources) == 1
    assert res.sources[0].url == f"{fixture_server.base_url}/media/small_clip.mp4"


@pytest.mark.asyncio
async def test_e2e_drm_dash_stops_and_reports(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/drm-dash", config=_TEST_CFG)
    assert res.status == ExtractionStatus.FAILED_DRM_PROTECTED
    assert res.sources == []
    assert any(s.kind == "dash_drm" for s in res.drm_signals)


@pytest.mark.asyncio
async def test_e2e_drm_eme_stops_and_reports(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/drm-eme", config=_TEST_CFG)
    assert res.status == ExtractionStatus.FAILED_DRM_PROTECTED
    assert res.sources == []
    assert any(s.kind == "eme" for s in res.drm_signals)


@pytest.mark.asyncio
async def test_e2e_no_video(fixture_server):
    res = await extract_media_async(f"{fixture_server.base_url}/no-video", config=_TEST_CFG)
    assert res.status == ExtractionStatus.NO_VIDEO_FOUND
    assert res.sources == []


def test_cli_single_url_and_json_and_interactive_prompt(fixture_server):
    # 1. Single URL Markdown output
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "video_src_extractor",
            f"{fixture_server.base_url}/direct-mp4",
            "--wait",
            "0.5",
            "--allow-private-networks",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "### Extraction Summary" in proc.stdout
    assert "- **Status:** `Success`" in proc.stdout
    assert "### Detected Media Sources" in proc.stdout
    assert "### Troubleshooting / Next Steps" not in proc.stdout

    # 2. Interactive stdin prompt (no positional URL)
    proc_prompt = subprocess.run(
        [
            sys.executable,
            "-m",
            "video_src_extractor",
            "--format",
            "json",
            "--wait",
            "0.5",
            "--allow-private-networks",
        ],
        input=f"{fixture_server.base_url}/lazy-hls\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_prompt.returncode == 0
    # Strip prompt prefix before JSON object
    json_start = proc_prompt.stdout.find("{")
    assert json_start != -1
    data = json.loads(proc_prompt.stdout[json_start:])
    assert data["status"] == "Partial (Stream Only)"
    assert data["sources"][0]["url"].endswith("/streams/master.m3u8")

    # 3. Interactive loop (-i) with exit code 0
    proc_loop = subprocess.run(
        [
            sys.executable,
            "-m",
            "video_src_extractor",
            "-i",
            "--wait",
            "0.5",
            "--allow-private-networks",
        ],
        input=f"{fixture_server.base_url}/no-video\nq\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_loop.returncode == 0
    assert "- **Status:** `No Video Found`" in proc_loop.stdout
