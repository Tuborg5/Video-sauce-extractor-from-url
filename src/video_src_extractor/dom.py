"""DOM inspection and playback triggering helpers for Playwright frames."""

from __future__ import annotations

from urllib.parse import urljoin

from .filters import is_blob_url
from .models import DomMediaCandidate

_DOM_INSPECT_SCRIPT = """
(isMainFrame) => {
  const videos = [];
  const iframes = [];
  const metas = [];
  const jsonld = [];

  for (const v of document.querySelectorAll('video')) {
    const style = window.getComputedStyle(v);
    const hidden = style.display === 'none' || style.visibility === 'hidden';
    const isLoopBg = Boolean(v.autoplay && v.muted && v.loop);
    const dims = {
      width: v.videoWidth || parseInt(v.getAttribute('width') || '0', 10) || null,
      height: v.videoHeight || parseInt(v.getAttribute('height') || '0', 10) || null,
    };
    const poster = v.getAttribute('poster') || null;
    const rawCandidates = [
      v.currentSrc,
      v.getAttribute('src'),
      v.getAttribute('data-src'),
      v.getAttribute('data-video-src'),
    ];
    for (const raw of rawCandidates) {
      if (raw && raw.trim()) {
        videos.push({
          url: raw.trim(),
          kind: 'video',
          mimeType: null,
          width: dims.width,
          height: dims.height,
          poster,
          isLoopBg: isLoopBg || hidden,
        });
      }
    }
    for (const s of v.querySelectorAll('source')) {
      for (const sRaw of [s.getAttribute('src'), s.getAttribute('data-src')]) {
        if (sRaw && sRaw.trim()) {
          videos.push({
            url: sRaw.trim(),
            kind: 'source',
            mimeType: s.getAttribute('type') || null,
            width: dims.width,
            height: dims.height,
            poster,
            isLoopBg: isLoopBg || hidden,
          });
        }
      }
    }
  }

  // Standalone <source> elements outside <video> (rare, but possible)
  for (const s of document.querySelectorAll('source')) {
    if (s.closest('video')) continue;
    for (const sRaw of [s.getAttribute('src'), s.getAttribute('data-src')]) {
      if (sRaw && sRaw.trim()) {
        videos.push({
          url: sRaw.trim(),
          kind: 'source',
          mimeType: s.getAttribute('type') || null,
          width: null,
          height: null,
          poster: null,
          isLoopBg: false,
        });
      }
    }
  }

  for (const f of document.querySelectorAll('iframe')) {
    for (const fRaw of [f.getAttribute('src'), f.getAttribute('data-src')]) {
      if (fRaw && fRaw.trim()) {
        iframes.push(fRaw.trim());
      }
    }
  }

  if (isMainFrame) {
    const getMeta = (attr, name) => {
      const el = document.querySelector(`meta[${attr}="${name}"]`);
      return el ? (el.getAttribute('content') || '').trim() : '';
    };
    const ogW = parseInt(getMeta('property', 'og:video:width') || '0', 10) || null;
    const ogH = parseInt(getMeta('property', 'og:video:height') || '0', 10) || null;
    const ogType = getMeta('property', 'og:video:type') || null;
    for (const prop of ['og:video', 'og:video:url', 'og:video:secure_url']) {
      const val = getMeta('property', prop) || getMeta('name', prop);
      if (val) {
        metas.push({ url: val, kind: 'og', mimeType: ogType, width: ogW, height: ogH });
      }
    }
    const twUrl = getMeta('name', 'twitter:player:stream') || getMeta('property', 'twitter:player:stream');
    if (twUrl) {
      const twType = getMeta('name', 'twitter:player:stream:content_type') || null;
      metas.push({ url: twUrl, kind: 'twitter', mimeType: twType, width: null, height: null });
    }

    for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
      try {
        const data = JSON.parse(script.textContent || '');
        const walk = (node) => {
          if (!node || typeof node !== 'object') return;
          if (Array.isArray(node)) { node.forEach(walk); return; }
          const t = node['@type'];
          const isVideoObj = t === 'VideoObject' || (Array.isArray(t) && t.includes('VideoObject'));
          if (isVideoObj && typeof node.contentUrl === 'string' && node.contentUrl.trim()) {
            jsonld.push({
              url: node.contentUrl.trim(),
              kind: 'jsonld',
              mimeType: node.encodingFormat || null,
              width: parseInt(node.width || '0', 10) || null,
              height: parseInt(node.height || '0', 10) || null,
            });
          }
          for (const v of Object.values(node)) walk(v);
        };
        walk(data);
      } catch (_) {}
    }
  }

  return {
    baseURI: document.baseURI || window.location.href,
    videos,
    iframes,
    metas,
    jsonld,
  };
}
"""

_PLAY_SELECTORS: tuple[str, ...] = (
    # Known player overlays & big play buttons
    ".vjs-big-play-button",
    ".plyr__control--overlaid",
    ".jw-icon-display",
    ".jw-display-icon-container",
    ".fp-play",
    ".shaka-play-button",
    ".ytp-large-play-button",
    '[data-plyr="play"]',
    # Semantic play buttons
    'button[aria-label*="play" i]',
    '[role="button"][aria-label*="play" i]',
    'button[title*="play" i]',
    'button[class*="play" i]',
    '[class*="play-button" i]',
    '[class*="play-btn" i]',
    '[data-testid*="play" i]',
    # Video elements / overlays directly
    "video",
)


def _resolve_preserving_signed(raw_url: str, base_url: str) -> str:
    """Resolve relative URLs against base_url without touching absolute/blob URLs."""
    cleaned = raw_url.strip()
    if cleaned.startswith(("http://", "https://", "blob:", "data:")):
        return cleaned
    return urljoin(base_url, cleaned)


async def inspect_frame_dom(
    frame,
    *,
    is_main_frame: bool = False,
) -> tuple[list[DomMediaCandidate], list[str], list[str]]:
    """
    Inspect a Playwright frame for video/source/iframe/meta/JSON-LD media references.

    Returns (candidates, blob_urls, iframe_urls).
    """
    candidates: list[DomMediaCandidate] = []
    blob_urls: list[str] = []
    iframe_urls: list[str] = []

    try:
        data = await frame.evaluate(_DOM_INSPECT_SCRIPT, is_main_frame)
    except Exception:
        return candidates, blob_urls, iframe_urls

    base_url = data.get("baseURI") or frame.url or ""
    frame_url = frame.url or base_url

    for item in data.get("videos", []) + data.get("metas", []) + data.get("jsonld", []):
        raw_url = str(item.get("url") or "").strip()
        if not raw_url:
            continue
        resolved = _resolve_preserving_signed(raw_url, base_url)
        if is_blob_url(resolved):
            if resolved not in blob_urls:
                blob_urls.append(resolved)
            continue
        if resolved.startswith(("data:", "javascript:")):
            continue

        poster = item.get("poster")
        if poster:
            poster = _resolve_preserving_signed(str(poster), base_url)

        candidates.append(
            DomMediaCandidate(
                url=resolved,
                source_kind=item.get("kind", "video"),
                mime_type=item.get("mimeType"),
                width=item.get("width"),
                height=item.get("height"),
                poster=poster,
                is_loop_background=bool(item.get("isLoopBg", False)),
                frame_url=frame_url,
            )
        )

    for raw_iframe in data.get("iframes", []):
        resolved_iframe = _resolve_preserving_signed(str(raw_iframe), base_url)
        if resolved_iframe not in iframe_urls:
            iframe_urls.append(resolved_iframe)

    return candidates, blob_urls, iframe_urls


_THUMBNAIL_INSPECT_SCRIPT = """
(isMainFrame) => {
  const posters = [];
  const jsonldThumbs = [];
  const metaThumbs = [];

  for (const v of document.querySelectorAll('video')) {
    const poster = (v.getAttribute('poster') || '').trim();
    if (poster) {
      const isLoopBg = Boolean(v.autoplay && v.muted && v.loop);
      posters.push({ url: poster, isLoopBg });
    }
  }

  if (isMainFrame) {
    const pushThumb = (val) => {
      if (!val) return;
      if (typeof val === 'string' && val.trim()) {
        jsonldThumbs.push(val.trim());
      } else if (Array.isArray(val)) {
        val.forEach(pushThumb);
      } else if (typeof val === 'object' && typeof val.url === 'string' && val.url.trim()) {
        jsonldThumbs.push(val.url.trim());
      }
    };

    for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
      try {
        const data = JSON.parse(script.textContent || '');
        const walk = (node) => {
          if (!node || typeof node !== 'object') return;
          if (Array.isArray(node)) { node.forEach(walk); return; }
          const t = node['@type'];
          const isVideoObj = t === 'VideoObject' || (Array.isArray(t) && t.includes('VideoObject'));
          if (isVideoObj && node.thumbnailUrl) {
            pushThumb(node.thumbnailUrl);
          }
          for (const v of Object.values(node)) walk(v);
        };
        walk(data);
      } catch (_) {}
    }

    const getMeta = (attr, name) => {
      const el = document.querySelector(`meta[${attr}="${name}"]`);
      return el ? (el.getAttribute('content') || '').trim() : '';
    };
    for (const [attr, name] of [
      ['property', 'og:image:secure_url'],
      ['property', 'og:image'],
      ['name', 'og:image'],
      ['name', 'twitter:image'],
      ['property', 'twitter:image'],
    ]) {
      const val = getMeta(attr, name);
      if (val) metaThumbs.push(val);
    }
  }

  // Priority: non-loop <video poster>, JSON-LD thumbnailUrl, og:image/twitter:image, loop <video poster>
  const ordered = [
    ...posters.filter(p => !p.isLoopBg).map(p => p.url),
    ...jsonldThumbs,
    ...metaThumbs,
    ...posters.filter(p => p.isLoopBg).map(p => p.url),
  ];

  return {
    baseURI: document.baseURI || window.location.href,
    urls: ordered,
  };
}
"""


async def inspect_frame_thumbnails(
    frame,
    *,
    is_main_frame: bool = False,
) -> list[str]:
    """Extract ordered candidate thumbnail URLs (<video poster>, JSON-LD, og:image, twitter:image)."""
    try:
        data = await frame.evaluate(_THUMBNAIL_INSPECT_SCRIPT, is_main_frame)
    except Exception:
        return []

    base_url = data.get("baseURI") or frame.url or ""
    results: list[str] = []
    for raw in data.get("urls", []):
        resolved = _resolve_preserving_signed(str(raw), base_url)
        if resolved.startswith(("http://", "https://")) and resolved not in results:
            results.append(resolved)
    return results


async def trigger_playback_in_frame(frame) -> bool:
    """
    Locate visible play buttons, overlays, or <video> containers and click them.

    Returns True if at least one element click succeeded.
    """
    clicks = 0
    for selector in _PLAY_SELECTORS:
        if clicks >= 2:
            break
        try:
            locator = frame.locator(selector)
            count = min(await locator.count(), 3)
        except Exception:
            continue

        for idx in range(count):
            if clicks >= 2:
                break
            el = locator.nth(idx)
            try:
                if not await el.is_visible():
                    continue
                tag_name = await el.evaluate("e => e.tagName.toLowerCase()")
                # Avoid clicking external navigation links
                if tag_name == "a":
                    href = await el.get_attribute("href")
                    if href and href.startswith(("http://", "https://")):
                        continue
                await el.click(timeout=2000)
                clicks += 1
            except Exception:
                continue

    return clicks > 0
