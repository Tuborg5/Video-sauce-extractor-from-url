"""Unit tests for URL classification, size parsing, ad filtering, and deduplication."""

from video_src_extractor.filters import (
    classify_media_format,
    deduplicate_and_filter_sources,
    extract_resolution_from_url,
    is_ad_url,
    is_blob_url,
    parse_total_size_bytes,
)
from video_src_extractor.models import MediaFormat, MediaSource


def test_classify_media_format_extensions_and_headers():
    assert classify_media_format("https://cdn.example.com/video.mp4?token=abc") == MediaFormat.DIRECT_MP4
    assert classify_media_format("https://cdn.example.com/clip.webm") == MediaFormat.DIRECT_WEBM
    assert classify_media_format("https://cdn.example.com/clip.mov") == MediaFormat.DIRECT_MOV
    assert classify_media_format("https://cdn.example.com/master.m3u8?e=123") == MediaFormat.HLS
    assert classify_media_format("https://cdn.example.com/stream.mpd") == MediaFormat.DASH
    assert classify_media_format("https://cdn.example.com/seg1.ts") == MediaFormat.TS_SEGMENT
    assert classify_media_format("https://cdn.example.com/api/playlist", "application/vnd.apple.mpegurl") == MediaFormat.HLS
    assert classify_media_format("https://cdn.example.com/api/dash", "application/dash+xml; charset=utf-8") == MediaFormat.DASH
    assert classify_media_format("https://cdn.example.com/stream", "video/mp4") == MediaFormat.DIRECT_MP4
    assert classify_media_format("blob:https://example.com/1234-5678") is None


def test_is_blob_and_ad_url():
    assert is_blob_url("blob:https://example.com/uuid")
    assert not is_blob_url("https://example.com/video.mp4")
    assert is_ad_url("https://pubads.g.doubleclick.net/gampad/ads?sz=640x480")
    assert is_ad_url("https://imasdk.googleapis.com/js/sdkloader/ima3.js")
    assert is_ad_url("https://example.com/ads/preroll.mp4")
    assert not is_ad_url("https://cdn.example.com/videos/feature.mp4")


def test_parse_total_size_bytes_prioritizes_content_range():
    headers = {
        "Content-Length": "1024",
        "Content-Range": "bytes 0-1023/20971520",
    }
    assert parse_total_size_bytes(headers) == 20971520
    assert parse_total_size_bytes({"Content-Length": "600000"}) == 600000
    assert parse_total_size_bytes({"Content-Range": "bytes 0-500/*"}) is None


def test_extract_resolution_from_url():
    assert extract_resolution_from_url("https://cdn.example.com/v/1920x1080/vid.mp4") == "1920x1080"
    assert extract_resolution_from_url("https://cdn.example.com/vid_1080p.mp4") == "1080p"
    assert extract_resolution_from_url("https://cdn.example.com/4k/vid.mp4") == "2160p (4K)"
    assert extract_resolution_from_url("https://cdn.example.com/vid.mp4") is None


def test_deduplicate_preserves_signed_tokens_and_filters_small_and_ads():
    signed_url = "https://cdn.example.com/video.mp4?token=abc%2B123&exp=9999"
    sources = [
        MediaSource(url=signed_url, media_format=MediaFormat.DIRECT_MP4, resolution="Unknown", size_bytes=None, discovery_source="dom:video"),
        MediaSource(url=signed_url, media_format=MediaFormat.DIRECT_MP4, resolution="1080p", size_bytes=800_000, discovery_source="network"),
        MediaSource(url="https://doubleclick.net/ads/preroll.mp4", media_format=MediaFormat.DIRECT_MP4, size_bytes=900_000),
        MediaSource(url="https://cdn.example.com/loop.mp4", media_format=MediaFormat.DIRECT_MP4, size_bytes=120_000, is_fallback_candidate=True),
    ]
    filtered, notes = deduplicate_and_filter_sources(sources)
    assert len(filtered) == 1
    assert filtered[0].url == signed_url
    assert filtered[0].resolution == "1080p"
    assert filtered[0].size_bytes == 800_000
    assert any("ad-network" in n for n in notes)
    assert any("<500 KB" in n for n in notes)


def test_manifests_bypass_500kb_floor_and_suppress_ts_segments():
    sources = [
        MediaSource(url="https://cdn.example.com/master.m3u8", media_format=MediaFormat.HLS, size_bytes=450, is_stream=True),
        MediaSource(url="https://cdn.example.com/720p.m3u8", media_format=MediaFormat.HLS, size_bytes=300, is_stream=True),
        MediaSource(url="https://cdn.example.com/seg0.ts", media_format=MediaFormat.TS_SEGMENT, size_bytes=150_000, is_stream=True),
    ]
    filtered, _ = deduplicate_and_filter_sources(
        sources, variant_playlist_urls={"https://cdn.example.com/720p.m3u8"}
    )
    assert [s.url for s in filtered] == ["https://cdn.example.com/master.m3u8"]


def test_fallback_returns_small_video_when_no_primary_exists():
    sources = [
        MediaSource(url="https://cdn.example.com/tiny.mp4", media_format=MediaFormat.DIRECT_MP4, size_bytes=120_000),
    ]
    filtered, notes = deduplicate_and_filter_sources(sources)
    assert len(filtered) == 1
    assert filtered[0].url == "https://cdn.example.com/tiny.mp4"
    assert any("fallback" in n.lower() for n in notes)
