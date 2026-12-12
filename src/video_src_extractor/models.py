"""Data models for media extraction, inspection, and reporting."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal


class ExtractionStatus(str, Enum):
    """Final extraction status reported in the Extraction Summary."""

    SUCCESS = "Success"
    PARTIAL_STREAM_ONLY = "Partial (Stream Only)"
    FAILED_DRM_PROTECTED = "Failed (DRM/Protected)"
    NO_VIDEO_FOUND = "No Video Found"


class MediaFormat(str, Enum):
    """Classified format/type of a detected media source."""

    DIRECT_MP4 = "Direct MP4"
    DIRECT_WEBM = "Direct WebM"
    DIRECT_MOV = "Direct MOV"
    DIRECT_MKV = "Direct MKV"
    DIRECT_VIDEO = "Direct Video"
    HLS = "HLS Stream (.m3u8)"
    DASH = "DASH Stream (.mpd)"
    TS_SEGMENT = "MPEG-TS Segment (.ts)"
    FMP4_SEGMENT = "fMP4 Segment (.m4s)"


@dataclass
class CapturedRequest:
    """Network request/response pair observed during page inspection."""

    url: str
    method: str
    resource_type: str
    request_headers: dict[str, str] = field(default_factory=dict)
    frame_url: str | None = None
    status: int | None = None
    response_headers: dict[str, str] = field(default_factory=dict)
    content_type: str | None = None
    content_length: int | None = None
    total_size_bytes: int | None = None
    body_text: str | None = None


@dataclass
class DomMediaCandidate:
    """Media candidate extracted from rendered DOM or document metadata."""

    url: str
    source_kind: Literal["video", "source", "og", "twitter", "jsonld"]
    mime_type: str | None = None
    width: int | None = None
    height: int | None = None
    poster: str | None = None
    is_loop_background: bool = False
    frame_url: str | None = None


@dataclass
class DrmSignal:
    """Signal indicating DRM encryption, paywall, or anti-bot gate."""

    kind: Literal["eme", "hls_drm", "dash_drm", "license_request", "paywall", "captcha"]
    detail: str


@dataclass
class MediaSource:
    """Verified or deduplicated media source ready for reporting."""

    url: str
    media_format: MediaFormat
    resolution: str = "Unknown"
    required_headers: str = "None"
    required_headers_dict: dict[str, str] = field(default_factory=dict)
    requires_cookies: bool = False
    size_bytes: int | None = None
    is_stream: bool = False
    discovery_source: str = "network"
    is_fallback_candidate: bool = False
    frame_url: str | None = None
    is_variant_playlist: bool = False


@dataclass
class ExtractionResult:
    """Complete result of scanning a target URL."""

    target_url: str
    status: ExtractionStatus
    sources: list[MediaSource] = field(default_factory=list)
    drm_signals: list[DrmSignal] = field(default_factory=list)
    blob_urls_detected: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    error: str | None = None
    page_title: str | None = None
    thumbnail_url: str | None = None
    thumbnail_bytes: bytes | None = None
