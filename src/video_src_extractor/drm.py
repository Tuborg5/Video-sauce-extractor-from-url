"""Passive DRM, paywall, and anti-bot restriction detection."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from .models import DrmSignal

# Passive read-only observer for browser Encrypted Media Extensions (EME) API.
# Records requested key systems without altering or blocking browser behavior.
EME_OBSERVER_INIT_SCRIPT = """
(() => {
  if (typeof navigator !== 'undefined' && typeof navigator.requestMediaKeySystemAccess === 'function') {
    const orig = navigator.requestMediaKeySystemAccess.bind(navigator);
    window.__vse_eme_calls = window.__vse_eme_calls || [];
    navigator.requestMediaKeySystemAccess = function(keySystem, supportedConfigurations) {
      try {
        window.__vse_eme_calls.push({
          keySystem: String(keySystem || ''),
          timestamp: Date.now(),
        });
      } catch (_) {}
      return orig(keySystem, supportedConfigurations);
    };
  }
})();
"""

_LICENSE_HOST_HINTS: tuple[str, ...] = (
    "widevine",
    "playready",
    "fairplay",
    "license",
    "drm",
    "wvproxy",
)

_LICENSE_PATH_RE = re.compile(
    r"(?:/widevine|/playready|/fairplay|/drm/license|license\.widevine|wvproxy|fairplay[-_]?license)",
    re.IGNORECASE,
)

_CAPTCHA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Cloudflare Turnstile / Human Verification", re.compile(r"challenges\.cloudflare\.com|cf-turnstile|verify you are human", re.IGNORECASE)),
    ("reCAPTCHA gate", re.compile(r"google\.com/recaptcha|g-recaptcha", re.IGNORECASE)),
    ("hCaptcha gate", re.compile(r"hcaptcha\.com/1/api\.js|h-captcha", re.IGNORECASE)),
)

_PAYWALL_TEXT_RE = re.compile(
    r"(?:subscribe to watch|sign in to watch|members[- ]only|requires a subscription|paywall)",
    re.IGNORECASE,
)


def _friendly_key_system(key_system: str) -> str:
    lower = key_system.lower()
    if "widevine" in lower:
        return f"Widevine ({key_system})"
    if "playready" in lower:
        return f"PlayReady ({key_system})"
    if "fairplay" in lower or "fps" in lower:
        return f"FairPlay ({key_system})"
    return key_system


def detect_license_request(url: str, content_type: str | None = None) -> DrmSignal | None:
    """Detect outgoing/incoming DRM license server requests."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path_and_query = f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path

    if _LICENSE_PATH_RE.search(path_and_query):
        return DrmSignal(
            kind="license_request",
            detail=f"Detected DRM license request endpoint: {url}",
        )
    if any(hint in host for hint in ("widevine", "playready", "fairplay", "wvproxy")):
        return DrmSignal(
            kind="license_request",
            detail=f"Detected DRM license host request: {url}",
        )
    if content_type and "octet-stream" in content_type.lower() and any(h in host for h in _LICENSE_HOST_HINTS):
        return DrmSignal(
            kind="license_request",
            detail=f"Detected binary DRM license exchange: {url}",
        )
    return None


def detect_page_restrictions(
    status_code: int | None,
    title: str,
    body_text: str,
    html: str,
) -> list[DrmSignal]:
    """Check HTTP status and rendered page content for auth walls or CAPTCHAs."""
    signals: list[DrmSignal] = []

    if status_code in (401, 403):
        # Check whether it is an anti-bot CAPTCHA vs HTTP auth/paywall
        matched_captcha = False
        combined = f"{title}\n{html}"
        for label, pat in _CAPTCHA_PATTERNS:
            if pat.search(combined):
                signals.append(DrmSignal(kind="captcha", detail=f"Blocked by {label} (HTTP {status_code})."))
                matched_captcha = True
                break
        if not matched_captcha:
            signals.append(
                DrmSignal(
                    kind="paywall",
                    detail=f"Target page returned HTTP {status_code} (authentication or access restriction).",
                )
            )
        return signals

    combined = f"{title}\n{html}"
    for label, pat in _CAPTCHA_PATTERNS:
        if pat.search(combined) and len(body_text.strip()) < 2500:
            signals.append(DrmSignal(kind="captcha", detail=f"Page appears gated by {label}."))
            return signals

    if status_code == 402 or (len(body_text.strip()) < 2000 and _PAYWALL_TEXT_RE.search(body_text)):
        signals.append(
            DrmSignal(
                kind="paywall",
                detail="Page indicates content is behind an authenticated paywall or subscription.",
            )
        )

    return signals


async def collect_eme_signals(page) -> list[DrmSignal]:
    """Collect any EME requestMediaKeySystemAccess calls recorded across frames."""
    signals: list[DrmSignal] = []
    seen: set[str] = set()
    for frame in page.frames:
        try:
            calls = await frame.evaluate("() => window.__vse_eme_calls || []")
        except Exception:
            continue
        if not isinstance(calls, list):
            continue
        for item in calls:
            ks = str(item.get("keySystem", "")).strip()
            if ks and ks not in seen:
                seen.add(ks)
                signals.append(
                    DrmSignal(
                        kind="eme",
                        detail=f"Browser EME requested protected key system: {_friendly_key_system(ks)}.",
                    )
                )
    return signals
