"""HLS (.m3u8) and DASH (.mpd) manifest parsers for metadata and DRM detection."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.parse import urljoin

from .filters import format_dimensions
from .models import DrmSignal
from .security import MAX_HLS_LINES, MAX_MANIFEST_BYTES, is_http_url

# Standard DRM UUIDs
_WIDEVINE_UUID = "edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"
_PLAYREADY_UUID = "9a04f079-9840-4286-ab92-e65be0885f95"
_FAIRPLAY_UUID = "94ce86fb-07ff-4f43-adb8-93d2fa968ca2"
_FAIRPLAY_KEYFORMAT = "com.apple.streamingkeydelivery"

_HLS_RESOLUTION_RE = re.compile(r"RESOLUTION\s*=\s*(\d+)x(\d+)", re.IGNORECASE)
_HLS_BANDWIDTH_RE = re.compile(r"BANDWIDTH\s*=\s*(\d+)", re.IGNORECASE)
_HLS_METHOD_RE = re.compile(r"METHOD\s*=\s*([A-Z0-9\-]+)", re.IGNORECASE)
_HLS_KEYFORMAT_RE = re.compile(r'KEYFORMAT\s*=\s*"([^"]+)"', re.IGNORECASE)
_XML_DANGEROUS_DECL_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


@dataclass
class ManifestAnalysis:
    """Metadata and DRM findings extracted from an HLS or DASH manifest."""

    resolutions: list[str] = field(default_factory=list)
    max_resolution: str | None = None
    is_master_playlist: bool = False
    drm_signals: list[DrmSignal] = field(default_factory=list)
    variant_urls: list[str] = field(default_factory=list)
    encryption_note: str | None = None


def _summarize_resolutions(dims: list[tuple[int, int]]) -> tuple[list[str], str | None]:
    """Deduplicate, sort ascending by height, and build a human-readable resolution summary."""
    if not dims:
        return [], None
    unique = sorted(set(dims), key=lambda d: (d[1], d[0]))
    labels: list[str] = []
    for w, h in unique:
        lbl = format_dimensions(w, h)
        if lbl and lbl not in labels:
            labels.append(lbl)
    if not labels:
        return [], None
    if len(labels) == 1:
        return labels, labels[0]
    short_labels = [f"{h}p" if h >= 240 else f"{w}x{h}" for w, h in unique]
    dedup_short = list(dict.fromkeys(short_labels))
    max_lbl = labels[-1]
    return labels, f"Up to {max_lbl} (variants: {', '.join(dedup_short)})"


def _identify_drm_system(text: str) -> str | None:
    lower = text.lower()
    if _WIDEVINE_UUID in lower or "widevine" in lower:
        return "Widevine"
    if _PLAYREADY_UUID in lower or "playready" in lower:
        return "PlayReady"
    if _FAIRPLAY_UUID in lower or _FAIRPLAY_KEYFORMAT in lower or "fairplay" in lower:
        return "FairPlay"
    return None


def parse_hls_manifest(text: str, base_url: str) -> ManifestAnalysis:
    """Parse an HLS .m3u8 playlist for resolution variants, child URLs, and DRM keys."""
    analysis = ManifestAnalysis()
    if not text or len(text) > MAX_MANIFEST_BYTES:
        return analysis

    dims: list[tuple[int, int]] = []
    expect_variant_uri = False

    for line_idx, raw_line in enumerate(text.splitlines()):
        if line_idx >= MAX_HLS_LINES:
            break
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-STREAM-INF"):
            analysis.is_master_playlist = True
            expect_variant_uri = True
            res_match = _HLS_RESOLUTION_RE.search(line)
            if res_match:
                dims.append((int(res_match.group(1)), int(res_match.group(2))))
            continue

        if expect_variant_uri and not line.startswith("#"):
            variant_url = urljoin(base_url, line)
            if is_http_url(variant_url):
                analysis.variant_urls.append(variant_url)
            expect_variant_uri = False
            continue
        expect_variant_uri = False

        if line.startswith("#EXT-X-KEY") or line.startswith("#EXT-X-SESSION-KEY"):
            method_m = _HLS_METHOD_RE.search(line)
            method = method_m.group(1).upper() if method_m else ""
            if method == "NONE":
                continue

            keyformat_m = _HLS_KEYFORMAT_RE.search(line)
            keyformat = keyformat_m.group(1) if keyformat_m else ""
            drm_sys = _identify_drm_system(f"{keyformat} {line}")

            if drm_sys:
                analysis.drm_signals.append(
                    DrmSignal(
                        kind="hls_drm",
                        detail=f"HLS manifest declares {drm_sys} DRM ({method or 'encrypted'}).",
                    )
                )
            elif method in ("SAMPLE-AES", "SAMPLE-AES-CTR", "SAMPLE-AES-CENC"):
                analysis.drm_signals.append(
                    DrmSignal(
                        kind="hls_drm",
                        detail=f"HLS manifest uses {method} encrypted stream protection.",
                    )
                )
            elif method == "AES-128":
                analysis.encryption_note = "HLS playlist uses standard AES-128 segment encryption."

    labels, summary = _summarize_resolutions(dims)
    analysis.resolutions = labels
    analysis.max_resolution = summary
    return analysis


def parse_dash_manifest(text: str, base_url: str) -> ManifestAnalysis:
    """Parse a DASH .mpd XML manifest for Representation resolutions and ContentProtection DRM."""
    analysis = ManifestAnalysis()
    if not text or len(text) > MAX_MANIFEST_BYTES:
        return analysis
    if _XML_DANGEROUS_DECL_RE.search(text):
        return analysis

    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return analysis

    dims: list[tuple[int, int]] = []
    has_cenc_mp4protection = False
    drm_systems: list[str] = []

    def _walk(
        elem: ET.Element,
        parent_width: str | None = None,
        parent_height: str | None = None,
    ) -> None:
        nonlocal has_cenc_mp4protection
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag

        next_w = parent_width
        next_h = parent_height
        if tag == "AdaptationSet":
            next_w = elem.attrib.get("width") or parent_width
            next_h = elem.attrib.get("height") or parent_height
        elif tag == "Representation":
            w_str = elem.attrib.get("width") or parent_width
            h_str = elem.attrib.get("height") or parent_height
            if w_str and h_str:
                try:
                    w, h = int(w_str), int(h_str)
                    if w > 0 and h > 0:
                        dims.append((w, h))
                except ValueError:
                    pass
        elif tag == "ContentProtection":
            scheme = elem.attrib.get("schemeIdUri", "")
            value = elem.attrib.get("value", "")
            drm_sys = _identify_drm_system(scheme)
            if drm_sys:
                if drm_sys not in drm_systems:
                    drm_systems.append(drm_sys)
            elif "mp4protection" in scheme.lower() and value.lower() in ("cenc", "cbcs", "cbc1", "cens"):
                has_cenc_mp4protection = True

        for child in elem:
            _walk(child, next_w, next_h)

    _walk(root)

    for sys_name in drm_systems:
        analysis.drm_signals.append(
            DrmSignal(
                kind="dash_drm",
                detail=f"DASH manifest declares {sys_name} ContentProtection.",
            )
        )
    if has_cenc_mp4protection and not drm_systems:
        analysis.drm_signals.append(
            DrmSignal(
                kind="dash_drm",
                detail="DASH manifest declares CENC/CBCS mp4protection encryption.",
            )
        )

    labels, summary = _summarize_resolutions(dims)
    analysis.resolutions = labels
    analysis.max_resolution = summary
    return analysis
