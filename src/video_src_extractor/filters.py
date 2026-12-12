"""URL classification, ad/size filtering, and deduplication utilities."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

from .models import MediaFormat, MediaSource
from .security import is_http_url

MIN_PRIMARY_VIDEO_BYTES = 500 * 1024  # 500 KB

AD_DOMAIN_PATTERNS: tuple[str, ...] = (
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "imasdk.googleapis.com",
    "2mdn.net",
    "adnxs.com",
    "adsrvr.org",
    "rubiconproject.com",
    "pubmatic.com",
    "spotxchange.com",
    "taboola.com",
    "outbrain.com",
    "teads.tv",
    "innovid.com",
    "moatads.com",
    "amazon-adsystem.com",
    "criteo.com",
    "springserve.com",
    "vidible.tv",
    "adsystem.com",
    "serving-sys.com",
    "adform.net",
    "openx.net",
    "casalemedia.com",
    "flashtalking.com",
    "popads.net",
    "popcash.net",
    "propellerads.com",
    "exoclick.com",
    "juicyads.com",
    "trafficjunky.net",
    "adsterra.com",
    "hilltopads.net",
    "mgid.com",
    "revcontent.com",
    "clickadu.com",
    "admaven.com",
    "monetag.com",
)

TRACKER_DOMAIN_PATTERNS: tuple[str, ...] = (
    "google-analytics.com",
    "googletagmanager.com",
    "hotjar.com",
    "scorecardresearch.com",
    "quantserve.com",
    "clarity.ms",
    "newrelic.com",
    "nr-data.net",
    "sentry.io",
    "segment.io",
    "mixpanel.com",
    "amplitude.com",
    "connect.facebook.net",
)

AD_PATH_KEYWORDS: tuple[re.Pattern[str], ...] = (
    re.compile(r"/ads/", re.IGNORECASE),
    re.compile(r"/adserver/", re.IGNORECASE),
    re.compile(r"preroll", re.IGNORECASE),
    re.compile(r"/vast(?:/|$|\b)", re.IGNORECASE),
    re.compile(r"/vpaid(?:/|$|\b)", re.IGNORECASE),
    re.compile(r"doubleclick", re.IGNORECASE),
)

SKIP_IFRAME_DOMAINS: tuple[str, ...] = AD_DOMAIN_PATTERNS + (
    "recaptcha.net",
    "google.com/recaptcha",
    "hcaptcha.com",
    "challenges.cloudflare.com",
    "facebook.com/plugins",
    "platform.twitter.com",
)

_EXT_TO_FORMAT: dict[str, MediaFormat] = {
    ".mp4": MediaFormat.DIRECT_MP4,
    ".m4v": MediaFormat.DIRECT_MP4,
    ".webm": MediaFormat.DIRECT_WEBM,
    ".mov": MediaFormat.DIRECT_MOV,
    ".mkv": MediaFormat.DIRECT_MKV,
    ".m3u8": MediaFormat.HLS,
    ".mpd": MediaFormat.DASH,
    ".ts": MediaFormat.TS_SEGMENT,
    ".m4s": MediaFormat.FMP4_SEGMENT,
    ".cmfv": MediaFormat.FMP4_SEGMENT,
}

_CONTENT_TYPE_TO_FORMAT: dict[str, MediaFormat] = {
    "application/vnd.apple.mpegurl": MediaFormat.HLS,
    "application/x-mpegurl": MediaFormat.HLS,
    "audio/mpegurl": MediaFormat.HLS,
    "audio/x-mpegurl": MediaFormat.HLS,
    "application/dash+xml": MediaFormat.DASH,
    "video/mp4": MediaFormat.DIRECT_MP4,
    "video/webm": MediaFormat.DIRECT_WEBM,
    "video/quicktime": MediaFormat.DIRECT_MOV,
    "video/x-matroska": MediaFormat.DIRECT_MKV,
    "video/mp2t": MediaFormat.TS_SEGMENT,
}

_CONTENT_DISP_FILENAME_RE = re.compile(
    r"""filename\*?=(?:UTF-8''|")?([^";\r\n]+)"?""",
    re.IGNORECASE,
)

_GENERIC_CONTENT_TYPES: frozenset[str] = frozenset(
    {"application/octet-stream", "binary/octet-stream", "text/plain", ""}
)

_BLOCKED_RESOURCE_TYPES: frozenset[str] = frozenset({"font", "beacon", "csp_report"})

_RESOLUTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<!\d)(\d{3,4}x\d{3,4})(?!\d)", re.IGNORECASE),
    re.compile(r"(?<!\d)(2160p|1440p|1080p|720p|480p|360p|240p)(?!\w)", re.IGNORECASE),
    re.compile(r"(?:^|[/_\-.])(4k)(?:$|[/_\-.])", re.IGNORECASE),
)

_CONTENT_RANGE_RE = re.compile(r"bytes\s+\d+-\d+/(\d+|\*)", re.IGNORECASE)


def _domain_matches(host: str, patterns: tuple[str, ...]) -> bool:
    host_l = host.lower().rstrip(".")
    for pat in patterns:
        if "/" in pat:
            continue
        if host_l == pat or host_l.endswith("." + pat):
            return True
    return False


def is_ad_url(url: str) -> bool:
    """Return True if the URL matches known ad domains or ad path keywords."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if _domain_matches(host, AD_DOMAIN_PATTERNS):
        return True
    full_path = f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path
    return any(p.search(full_path) for p in AD_PATH_KEYWORDS)


def should_skip_iframe_url(url: str) -> bool:
    """Return True if an iframe URL belongs to a known ad or captcha/social widget."""
    if not url or url.startswith(("about:", "javascript:", "data:")):
        return True
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if _domain_matches(host, SKIP_IFRAME_DOMAINS):
        return True
    host_and_path = f"{host}{parsed.path}".lower()
    for pat in SKIP_IFRAME_DOMAINS:
        if "/" in pat and pat in host_and_path:
            return True
    return is_ad_url(url)


def is_blob_url(url: str) -> bool:
    """Return True if the URL uses the browser-internal blob: scheme."""
    return url.strip().lower().startswith("blob:")


def should_block_request_url(
    url: str,
    resource_type: str = "",
    *,
    capture_thumbnail: bool = False,
) -> bool:
    """Return True if a network request should be aborted for ad/tracker/junk blocking."""
    if is_ad_url(url):
        return True
    rtype = (resource_type or "").lower()
    if rtype != "document":
        host = urlparse(url).hostname or ""
        if _domain_matches(host, TRACKER_DOMAIN_PATTERNS):
            return True
    if rtype in _BLOCKED_RESOURCE_TYPES:
        return True
    if not capture_thumbnail and rtype == "image":
        return True
    return False


def _extract_content_disposition_filename(header_value: str | None) -> str:
    if not header_value:
        return ""
    match = _CONTENT_DISP_FILENAME_RE.search(header_value)
    if not match:
        return ""
    return unquote(match.group(1)).strip().lower()


def classify_media_format(
    url: str,
    content_type: str | None = None,
    *,
    content_disposition: str | None = None,
    resource_type: str | None = None,
) -> MediaFormat | None:
    """Classify an http(s) media URL and/or HTTP metadata into a MediaFormat."""
    if not is_http_url(url):
        return None

    parsed = urlparse(url)
    path_lower = parsed.path.lower()

    # Check explicit path extension (ignoring query/fragment)
    for ext, fmt in _EXT_TO_FORMAT.items():
        if path_lower.endswith(ext):
            return fmt

    # Check Content-Disposition filename extension if available
    disp_name = _extract_content_disposition_filename(content_disposition)
    if disp_name:
        for ext, fmt in _EXT_TO_FORMAT.items():
            if disp_name.endswith(ext):
                return fmt

    # Normalize content-type (strip parameters like ; charset=utf-8)
    ct_base = ""
    if content_type:
        ct_base = content_type.split(";", 1)[0].strip().lower()
        if ct_base in _CONTENT_TYPE_TO_FORMAT:
            return _CONTENT_TYPE_TO_FORMAT[ct_base]

    # Query/path hints combined with manifest or generic types
    full_lower = f"{path_lower}?{parsed.query.lower()}"
    if ct_base in _GENERIC_CONTENT_TYPES:
        if ".m3u8" in full_lower:
            return MediaFormat.HLS
        if ".mpd" in full_lower:
            return MediaFormat.DASH
        if ".mp4" in full_lower:
            return MediaFormat.DIRECT_MP4
        if ".webm" in full_lower:
            return MediaFormat.DIRECT_WEBM
        if ".mov" in full_lower:
            return MediaFormat.DIRECT_MOV

    if ct_base.startswith("video/"):
        return MediaFormat.DIRECT_VIDEO

    if (resource_type or "").lower() == "media" and ct_base in _GENERIC_CONTENT_TYPES:
        return MediaFormat.DIRECT_VIDEO

    return None


def is_stream_format(fmt: MediaFormat) -> bool:
    """Return True if the format represents an adaptive or segmented stream."""
    return fmt in (
        MediaFormat.HLS,
        MediaFormat.DASH,
        MediaFormat.TS_SEGMENT,
        MediaFormat.FMP4_SEGMENT,
    )


def is_manifest_format(fmt: MediaFormat) -> bool:
    """Return True if the format is an HLS or DASH manifest."""
    return fmt in (MediaFormat.HLS, MediaFormat.DASH)


def parse_total_size_bytes(headers: dict[str, str]) -> int | None:
    """Extract total resource byte size, prioritizing Content-Range over Content-Length."""
    lowered = {k.lower(): v for k, v in headers.items()}

    content_range = lowered.get("content-range", "")
    if content_range:
        match = _CONTENT_RANGE_RE.search(content_range)
        if match and match.group(1) != "*":
            try:
                return int(match.group(1))
            except ValueError:
                pass

    content_length = lowered.get("content-length", "")
    if content_length:
        try:
            return int(content_length.strip())
        except ValueError:
            pass

    return None


def extract_resolution_from_url(url: str) -> str | None:
    """Detect common resolution hints (e.g. 1920x1080, 1080p, 4k) in a URL."""
    parsed = urlparse(url)
    target = f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path
    for pattern in _RESOLUTION_PATTERNS:
        match = pattern.search(target)
        if match:
            val = match.group(1)
            if val.lower() == "4k":
                return "2160p (4K)"
            return val.lower() if "p" in val.lower() else val
    return None


def format_dimensions(width: int | None, height: int | None) -> str | None:
    """Format pixel width/height into a readable resolution label."""
    if not width or not height or width <= 0 or height <= 0:
        return None
    if height >= 2160:
        return f"2160p ({width}x{height})"
    if height >= 1440:
        return f"1440p ({width}x{height})"
    if height >= 1080:
        return f"1080p ({width}x{height})"
    if height >= 720:
        return f"720p ({width}x{height})"
    if height >= 480:
        return f"480p ({width}x{height})"
    if height >= 360:
        return f"360p ({width}x{height})"
    return f"{width}x{height}"


def _merge_source(existing: MediaSource, incoming: MediaSource) -> MediaSource:
    """Merge metadata from a duplicate URL capture without altering the URL."""
    if existing.resolution == "Unknown" and incoming.resolution != "Unknown":
        existing.resolution = incoming.resolution
    if existing.size_bytes is None and incoming.size_bytes is not None:
        existing.size_bytes = incoming.size_bytes
    if existing.frame_url is None and incoming.frame_url is not None:
        existing.frame_url = incoming.frame_url
    if existing.required_headers == "None" and incoming.required_headers != "None":
        existing.required_headers = incoming.required_headers
        existing.required_headers_dict = dict(incoming.required_headers_dict)
    existing.requires_cookies = existing.requires_cookies or incoming.requires_cookies
    existing.is_fallback_candidate = existing.is_fallback_candidate and incoming.is_fallback_candidate
    existing.is_variant_playlist = existing.is_variant_playlist or incoming.is_variant_playlist
    if existing.discovery_source != incoming.discovery_source:
        parts = set(existing.discovery_source.split("+")) | set(incoming.discovery_source.split("+"))
        existing.discovery_source = "+".join(sorted(parts))
    return existing


def deduplicate_and_filter_sources(
    sources: list[MediaSource],
    *,
    variant_playlist_urls: set[str] | None = None,
) -> tuple[list[MediaSource], list[str]]:
    """
    Deduplicate exact URLs and filter out ads, small/background clips, and raw .ts segments.

    Never alters query parameters or signed tokens on URLs.
    Never applies the 500 KB size floor to .m3u8 or .mpd manifests.
    """
    notes: list[str] = []
    deduped: dict[str, MediaSource] = {}
    for src in sources:
        if not src.url or is_blob_url(src.url):
            continue
        if variant_playlist_urls and src.url in variant_playlist_urls:
            src.is_variant_playlist = True
        if src.url in deduped:
            _merge_source(deduped[src.url], src)
        else:
            deduped[src.url] = src

    all_unique = list(deduped.values())
    if not all_unique:
        return [], notes

    # Partition out known ad URLs
    non_ad: list[MediaSource] = []
    ad_candidates: list[MediaSource] = []
    for src in all_unique:
        if is_ad_url(src.url):
            ad_candidates.append(src)
        else:
            non_ad.append(src)

    if ad_candidates and non_ad:
        notes.append(f"Filtered out {len(ad_candidates)} known ad-network URL(s).")

    pool = non_ad if non_ad else ad_candidates
    if not non_ad and ad_candidates:
        notes.append("No primary non-ad media found; falling back to ad-network candidates.")

    # Separate primary vs fallback (<500 KB non-manifest or UI loop background)
    primary: list[MediaSource] = []
    fallback: list[MediaSource] = []
    for src in pool:
        is_manifest = is_manifest_format(src.media_format)
        too_small = (
            not is_manifest
            and src.size_bytes is not None
            and src.size_bytes < MIN_PRIMARY_VIDEO_BYTES
        )
        if src.is_fallback_candidate or too_small:
            fallback.append(src)
        else:
            primary.append(src)

    if primary:
        chosen = primary
        if fallback:
            notes.append(
                f"Ignored {len(fallback)} small (<500 KB) or background loop video(s)."
            )
    else:
        chosen = fallback
        if fallback:
            notes.append(
                "No video >=500 KB found; returning smaller/background video candidate(s) as fallback."
            )

    # Suppress raw .ts / .m4s segments when any manifest (.m3u8 or .mpd) is present
    has_manifest = any(is_manifest_format(s.media_format) for s in chosen)
    if has_manifest:
        segment_formats = (MediaFormat.TS_SEGMENT, MediaFormat.FMP4_SEGMENT)
        seg_count = sum(1 for s in chosen if s.media_format in segment_formats)
        if seg_count:
            chosen = [s for s in chosen if s.media_format not in segment_formats]
            notes.append(f"Suppressed {seg_count} raw .ts/.m4s segment URL(s) because manifest was captured.")

    # If master manifests are present, suppress redundant sub-variant playlists listed by them
    has_master_or_non_variant_manifest = any(
        is_manifest_format(s.media_format) and not s.is_variant_playlist for s in chosen
    )
    if has_master_or_non_variant_manifest:
        variant_count = sum(1 for s in chosen if s.is_variant_playlist)
        if variant_count:
            chosen = [s for s in chosen if not s.is_variant_playlist]
            notes.append(f"Collapsed {variant_count} child variant playlist(s) covered by master manifest.")

    # Sort direct downloads before streams for clean presentation
    chosen.sort(key=lambda s: (1 if s.is_stream else 0, -(s.size_bytes or 0), s.url))
    return chosen, notes
