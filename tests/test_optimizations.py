"""Tests for extraction optimizations: ad blocking, OPTIONS filtering, Shadow DOM, programmatic play, and parallel validation."""

from __future__ import annotations

import httpx
import pytest

from video_src_extractor.cli import build_parser
from video_src_extractor.extractor import ExtractionConfig, extract_media_async
from video_src_extractor.filters import classify_media_format, should_block_request_url
from video_src_extractor.manifests import parse_dash_manifest
from video_src_extractor.models import ExtractionStatus, MediaFormat
from video_src_extractor.validator import validate_media_url


def test_format_classification_and_ad_blocking_helpers():
    assert classify_media_format("https://cdn.example.com/movie.mkv") == MediaFormat.DIRECT_MKV
    assert classify_media_format("https://cdn.example.com/seg1.m4s") == MediaFormat.FMP4_SEGMENT
    assert classify_media_format("https://cdn.example.com/video", "video/x-matroska") == MediaFormat.DIRECT_MKV
    assert (
        classify_media_format(
            "https://cdn.example.com/download?id=42",
            "application/octet-stream",
            content_disposition='attachment; filename="clip_720p.mp4"',
        )
        == MediaFormat.DIRECT_MP4
    )
    assert (
        classify_media_format(
            "https://cdn.example.com/stream?id=42",
            "application/octet-stream",
            resource_type="media",
        )
        == MediaFormat.DIRECT_VIDEO
    )

    assert should_block_request_url("https://exoclick.com/banner.js", "script") is True
    assert should_block_request_url("https://www.google-analytics.com/analytics.js", "script") is True
    assert should_block_request_url("https://cdn.example.com/font.woff2", "font") is True
    assert should_block_request_url("https://cdn.example.com/poster.jpg", "image", capture_thumbnail=False) is True
    assert should_block_request_url("https://cdn.example.com/poster.jpg", "image", capture_thumbnail=True) is False
    assert should_block_request_url("https://cdn.example.com/watch", "document") is False


def test_dash_manifest_inherits_adaptationset_dimensions():
    mpd = """<?xml version="1.0"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011">
  <Period>
    <AdaptationSet mimeType="video/mp4" width="1920" height="1080">
      <Representation id="1" bandwidth="4500000"/>
    </AdaptationSet>
  </Period>
</MPD>"""
    analysis = parse_dash_manifest(mpd, "https://cdn.example.com/manifest.mpd")
    assert analysis.max_resolution == "1080p (1920x1080)"


@pytest.mark.asyncio
async def test_validator_uses_observed_request_headers(fixture_server):
    base = fixture_server.base_url
    protected_url = f"{base}/protected/video.mp4?token=sig_abc123&exp=9999999999"
    async with httpx.AsyncClient(timeout=5.0) as client:
        outcome = await validate_media_url(
            protected_url,
            page_url=f"{base}/different-page",
            frame_url=f"{base}/different-frame",
            user_agent="TestAgent/1.0",
            cookies=[],
            client=client,
            allow_private_networks=True,
            observed_headers={"referer": f"{base}/referer-protected"},
        )
        assert outcome.reachable is True
        assert outcome.required_headers_dict["Referer"] == f"{base}/referer-protected"


@pytest.mark.asyncio
async def test_e2e_route_blocks_ads_and_trackers_before_network(fixture_server):
    fixture_server.reset_tracking()
    cfg_blocked = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=0.8,
        allow_private_networks=True,
        block_ads=True,
    )
    res_blocked = await extract_media_async(f"{fixture_server.base_url}/ad-blocked-page", config=cfg_blocked)
    assert res_blocked.status == ExtractionStatus.SUCCESS
    assert [s.url for s in res_blocked.sources] == [f"{fixture_server.base_url}/media/main_720p.mp4"]
    assert fixture_server.count_for("/ads/ad-script.js") == 0
    assert fixture_server.count_for("/ads/preroll.mp4") == 0

    fixture_server.reset_tracking()
    cfg_unblocked = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=0.8,
        allow_private_networks=True,
        block_ads=False,
    )
    res_unblocked = await extract_media_async(f"{fixture_server.base_url}/ad-blocked-page", config=cfg_unblocked)
    assert res_unblocked.status == ExtractionStatus.SUCCESS
    assert fixture_server.count_for("/ads/ad-script.js") >= 1


@pytest.mark.asyncio
async def test_e2e_options_preflight_does_not_overwrite_get_manifest(fixture_server):
    fixture_server.reset_tracking()
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=0.8,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/options-preflight", config=cfg)
    assert res.status == ExtractionStatus.PARTIAL_STREAM_ONLY
    assert len(res.sources) == 1
    assert res.sources[0].url == f"{fixture_server.secondary_url}/streams/master.m3u8"
    assert "1080p" in res.sources[0].resolution
    assert fixture_server.count_for("OPTIONS:/streams/master.m3u8") >= 1


@pytest.mark.asyncio
async def test_e2e_shadow_dom_video_extracted(fixture_server):
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=0.8,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/shadow-dom-video", config=cfg)
    assert res.status == ExtractionStatus.SUCCESS
    assert [s.url for s in res.sources] == [f"{fixture_server.base_url}/media/main_720p.mp4"]


@pytest.mark.asyncio
async def test_e2e_programmatic_play_triggers_lazy_stream(fixture_server):
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=1.5,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/programmatic-play", config=cfg)
    assert res.status == ExtractionStatus.PARTIAL_STREAM_ONLY
    assert len(res.sources) == 1
    assert res.sources[0].url == f"{fixture_server.base_url}/streams/master.m3u8"


@pytest.mark.asyncio
async def test_e2e_extensionless_content_disposition_media(fixture_server):
    cfg = ExtractionConfig(
        timeout_seconds=15.0,
        interaction_wait_seconds=1.0,
        allow_private_networks=True,
    )
    res = await extract_media_async(f"{fixture_server.base_url}/extensionless-cd-page", config=cfg)
    assert res.status == ExtractionStatus.SUCCESS
    assert len(res.sources) == 1
    assert res.sources[0].url == f"{fixture_server.base_url}/cdn/blob123"
    assert res.sources[0].media_format == MediaFormat.DIRECT_MP4


def test_cli_security_and_optimization_flags():
    parser = build_parser()
    defaults = parser.parse_args(["https://example.com"])
    assert defaults.allow_private_networks is False
    assert defaults.no_block_ads is False

    custom = parser.parse_args(["https://example.com", "--allow-private-networks", "--no-block-ads"])
    assert custom.allow_private_networks is True
    assert custom.no_block_ads is True
