# Release Notes — `video-src-extractor` v0.1.0

**Release Date:** December 11, 2026

## Overview
Initial release of `video-src-extractor`, a reusable Python and Playwright CLI tool and library for inspecting webpages, capturing underlying video URLs and streaming manifests, and generating structured extraction reports.

## What's New in v0.1.0

### Core Extraction Workflow
- **Static & DOM Inspection:** Inspects rendered `<video>`, `<source>`, and `<iframe>` elements (`src`, `data-src`, `poster`, dimensions) alongside Open Graph (`og:video*`), Twitter Card (`twitter:player:stream`), and JSON-LD `VideoObject` metadata.
- **Network Traffic Interception:** Monitors browser requests and responses for direct video files (`.mp4`, `.webm`, `.mov`), adaptive streaming manifests (`.m3u8`, `.mpd`), MPEG-TS segments (`.ts`), and `video/*` / HLS / DASH `Content-Type` headers.
- **Playback Triggering & Cross-Origin Iframes:** Automatically clicks visible play buttons, overlays, and `<video>` containers—including inside non-ad cross-origin `<iframe>` contexts—to capture lazy-loaded streams.
- **Manifest Analysis & Filtering:**
  - Parses HLS (`.m3u8`) and DASH (`.mpd`) manifests to extract resolution variants.
  - Deduplicates exact URLs without altering signed query parameters or tokens.
  - Filters out known ad-network domains, ad paths, and small (`< 500 KB`) or autoplay/muted/looping background clips (with fallback when no primary video is found).
  - Suppresses raw `.ts` segment URLs and child variant playlists when a master manifest is captured.
- **HTTP Header Validation:** Progressively probes captured URLs (`HEAD` / `Range` `GET`) to determine whether external access requires `User-Agent`, `Referer`, or session cookies.

### CLI & Reporting
- **Interactive & Single-URL Modes:** Run `video-src-extractor <url>`, omit the URL to be prompted, or use `-i` / `--interactive` to scan multiple URLs in a loop.
- **Structured Output:** Generates Markdown reports (`### Extraction Summary`, `### Detected Media Sources`, and conditional `### Troubleshooting / Next Steps` with `yt-dlp` and `ffmpeg` commands) or JSON (`--format json`).
- **Configuration Flags:** Supports `--timeout`, `--wait`, `--headful`, `--no-verify`, `-o/--output`, and `-v/--verbose`.

### DRM & Restriction Detection
- Passively detects Encrypted Media Extensions (`navigator.requestMediaKeySystemAccess`), DRM declarations in HLS/DASH manifests (Widevine, PlayReady, FairPlay), DRM license server requests, HTTP 401/403 paywalls, and CAPTCHA/anti-bot gates, halting extraction immediately when encountered.

## Requirements
- Python `>= 3.10`
- `playwright >= 1.48` (with Chromium installed via `playwright install chromium`)
- `httpx >= 0.27`

---

## Legal Notice & Acceptable Use

1. **Authorized & Public Access Only:** `video-src-extractor` is intended solely for inspecting publicly accessible webpages or webpages and media assets that you own or have explicit authorization to inspect. You are solely responsible for ensuring that your use of this software complies with all applicable local, national, and international laws, as well as the Terms of Service of any target website.
2. **No DRM Circumvention:** This tool does **not** bypass, decrypt, or circumvent Digital Rights Management (DRM), technical protection measures (TPMs), paywalls, authentication gates, or anti-bot/CAPTCHA challenges. In accordance with applicable copyright and anti-circumvention laws, extraction halts immediately whenever DRM or access restrictions are detected.
3. **Copyright & Intellectual Property:** Identifying or inspecting a media URL does not grant any license or right to download, copy, redistribute, or publicly perform copyrighted content. Always respect the intellectual property rights of content creators and rights holders.
4. **No Warranty & Limitation of Liability:** This software is provided **"AS IS"**, without warranty of any kind, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose, and non-infringement. In no event shall the authors or contributors be liable for any claim, damages, or other liability arising from the use or misuse of this software.
