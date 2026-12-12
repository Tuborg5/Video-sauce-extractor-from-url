"""DOM inspection and playback triggering helpers for Playwright frames."""

from __future__ import annotations

from urllib.parse import urljoin

from .filters import is_blob_url
from .models import DomMediaCandidate
from .security import is_http_url

_QUERY_ALL_DEEP_JS = """
const queryAllDeep = (selector) => {
  const results = [];
  const seen = new Set();
  const visit = (root) => {
    if (!root || typeof root.querySelectorAll !== 'function') return;
    for (const el of root.querySelectorAll(selector)) {
      if (!seen.has(el)) {
        seen.add(el);
        results.push(el);
      }
    }
    for (const el of root.querySelectorAll('*')) {
      if (el.shadowRoot) {
        visit(el.shadowRoot);
      }
    }
  };
  visit(document);
  return results;
};
"""

_DOM_INSPECT_SCRIPT = (
    """
(isMainFrame) => {
"""
    + _QUERY_ALL_DEEP_JS
    + """
  const videos = [];
  const iframes = [];
  const metas = [];
  const jsonld = [];

  for (const v of queryAllDeep('video')) {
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

  // Standalone <source> elements outside <video> (or inside Shadow DOM)
  for (const s of queryAllDeep('source')) {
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

  for (const f of queryAllDeep('iframe')) {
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
)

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
    "button.play",
    'button[class*="play-" i]',
    'button[class*="-play" i]',
    'button[class*="player-play" i]',
    '[class*="play-button" i]',
    '[class*="play-btn" i]',
    '[data-testid*="play" i]',
    # Video elements / overlays directly
    "video",
)

_PREP_AND_PROGRAMMATIC_PLAY_SCRIPT = (
    """
async () => {
"""
    + _QUERY_ALL_DEEP_JS
    + """
  let played = false;
  for (const el of queryAllDeep('video, iframe')) {
    try {
      el.scrollIntoView({ block: 'center', behavior: 'instant' });
    } catch (_) {}
  }
  for (const v of queryAllDeep('video')) {
    try {
      const rect = v.getBoundingClientRect();
      const style = window.getComputedStyle(v);
      if (style.display === 'none' || style.visibility === 'hidden') continue;
      if (rect.width < 10 || rect.height < 10) continue;
      if (v.paused) {
        let playEventFired = false;
        const onPlay = () => { playEventFired = true; };
        v.addEventListener('play', onPlay, { once: true });
        v.muted = true;
        const res = v.play();
        if (res && typeof res.then === 'function') {
          const ok = await Promise.race([
            res.then(() => true).catch(() => false),
            new Promise((resolve) => setTimeout(() => resolve(false), 150)),
          ]);
          if (ok || playEventFired || !v.paused) played = true;
        } else if (playEventFired || !v.paused) {
          played = true;
        }
        v.removeEventListener('play', onPlay);
      } else {
        played = true;
      }
    } catch (_) {}
  }
  return played;
}
"""
)

_CHECK_CLICK_SAFETY_SCRIPT = """
(el) => {
  const isUnsafeLink = (node) => {
    if (!node) return false;
    if (node.hasAttribute && node.hasAttribute('download')) return true;
    const dlAncestor = node.closest ? node.closest('[download]') : null;
    if (dlAncestor) return true;
    const anchor = node.tagName && node.tagName.toLowerCase() === 'a'
      ? node
      : (node.closest ? node.closest('a[href]') : null);
    if (!anchor) return false;
    if ((anchor.getAttribute('target') || '').toLowerCase() === '_blank') return true;
    const href = (anchor.getAttribute('href') || '').trim();
    if (!href || href === '#' || href.toLowerCase().startsWith('javascript:')) {
      return false;
    }
    return true;
  };

  if (isUnsafeLink(el)) return false;

  try {
    el.scrollIntoView({ block: 'center', behavior: 'instant' });
  } catch (_) {}

  const rect = el.getBoundingClientRect();
  if (!rect || rect.width <= 0 || rect.height <= 0) return false;

  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  const hit = document.elementFromPoint(cx, cy);
  if (hit && isUnsafeLink(hit)) return false;

  return true;
}
"""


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
        if not is_http_url(resolved):
            continue

        poster = item.get("poster")
        if poster:
            resolved_poster = _resolve_preserving_signed(str(poster), base_url)
            poster = resolved_poster if is_http_url(resolved_poster) else None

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
        if is_http_url(resolved_iframe) and resolved_iframe not in iframe_urls:
            iframe_urls.append(resolved_iframe)

    return candidates, blob_urls, iframe_urls


_THUMBNAIL_INSPECT_SCRIPT = (
    """
(isMainFrame) => {
"""
    + _QUERY_ALL_DEEP_JS
    + """
  const posters = [];
  const jsonldThumbs = [];
  const metaThumbs = [];

  for (const v of queryAllDeep('video')) {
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
)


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
        if is_http_url(resolved) and resolved not in results:
            results.append(resolved)
    return results


async def trigger_playback_in_frame(frame) -> bool:
    """
    Scroll lazy players into view, attempt muted programmatic play(), and safely click play controls.

    Returns True if programmatic playback started or at least one safe click succeeded.
    """
    programmatic_played = False
    try:
        programmatic_played = bool(await frame.evaluate(_PREP_AND_PROGRAMMATIC_PLAY_SCRIPT))
    except Exception:
        programmatic_played = False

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
                is_safe = await el.evaluate(_CHECK_CLICK_SAFETY_SCRIPT)
                if not is_safe:
                    continue
                await el.click(timeout=2000)
                clicks += 1
            except Exception:
                continue

    return programmatic_played or clicks > 0
