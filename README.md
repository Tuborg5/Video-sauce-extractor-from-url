# video-src-extractor

A reusable Python + Playwright CLI tool and library that inspects target webpages in headless Chromium, monitors network traffic, triggers lazy-loaded players (including cross-origin iframes), verifies external HTTP header requirements, and outputs a clean, structured Markdown (or JSON) media extraction report.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
playwright install chromium
```

## CLI Usage

### Scan a single URL
```bash
video-src-extractor "https://example.com/watch"
```

### Interactive prompt mode
Run without a URL to enter a single URL at a prompt, or pass `-i` / `--interactive` to scan multiple URLs in a loop:
```bash
video-src-extractor
video-src-extractor --interactive
```

### Options
```text
--format {markdown,json}   Output format (default: markdown)
--timeout SECONDS          Navigation and HTTP probe timeout (default: 30.0)
--wait SECONDS             Seconds to wait after clicking play triggers (default: 4.0)
--headful                  Show the Chromium browser window
--no-verify                Skip external HTTP header/size verification
--allow-private-networks   Allow scanning localhost/private network addresses
--no-block-ads             Disable route-level blocking of ads and trackers
-o, --output PATH          Also write the report to a file
-v, --verbose              Log diagnostic steps to stderr
```

You can also invoke it via module execution:
```bash
python -m video_src_extractor "https://example.com/watch"
```

## Desktop GUI

Launch the dark green PyQt6 desktop interface:
```bash
video-src-extractor-gui
# or via the main CLI flag (optionally pre-filling a URL):
video-src-extractor --gui "https://example.com/watch"
```

The GUI includes:
- A URL input field with **Extract** and **Clear** controls
- Checkbox toggles for **Verify URLs & Headers**, **Show Browser Window**, **Extended Wait (5s)**, **Capture Thumbnail**, and **JSON Output**
- A 16:9 **Preview** card displaying the video thumbnail (`<video poster>`, `og:image`, JSON-LD `thumbnailUrl`, or player screenshot fallback) with a quick **Play in Media Player** action
- A **Detected Sources** list with one-click **Play** and **Copy URL**, `yt-dlp`/`ffmpeg` quick-copy actions, an integrated **Media Player** tab (**Play / Pause** toggle, **Stop**, **-10s**, **+10s**, **Mute**, **Fullscreen**, seek bar, volume slider, and local file playback), and a **Full Report** viewer with **Copy Report** / **Save Report** buttons.

## Python API

```python
from video_src_extractor import ExtractionConfig, extract_media, format_markdown_report

result = extract_media(
    "https://example.com/watch",
    config=ExtractionConfig(interaction_wait_seconds=4.0),
)
print(format_markdown_report(result))
```

## Example Output

```markdown
### Extraction Summary
- **Target URL:** `https://example.com/watch`
- **Status:** `Partial (Stream Only)`

### Detected Media Sources
- **Media URL:** `https://cdn.example.com/streams/master.m3u8`
- **Format / Type:** HLS Stream (.m3u8)
- **Resolution / Quality:** Up to 1080p (1920x1080) (variants: 720p, 1080p)
- **Required Headers:** Requires Referer: https://example.com/watch

### Troubleshooting / Next Steps
- Direct `.mp4` download was unavailable; the site serves segmented adaptive media (HLS Stream (.m3u8)). The DOM `<video>` element uses a `blob:` URL mask, so the underlying manifest was captured via network traffic.
- Next step (`yt-dlp`): `yt-dlp --referer https://example.com/watch https://cdn.example.com/streams/master.m3u8`
- Next step (`ffmpeg`): `ffmpeg -headers 'Referer: https://example.com/watch\r\n' -i https://cdn.example.com/streams/master.m3u8 -c copy output.mp4`
```

## Compliance & DRM Boundaries

- **No DRM Circumvention:** Automatically detects Widevine, PlayReady, FairPlay, EME `requestMediaKeySystemAccess` calls, DRM license server requests, and authenticated paywalls/CAPTCHAs, stopping immediately and reporting `Failed (DRM/Protected)` without attempting bypasses.
- **No Token Guessing:** Never modifies query parameters, signatures, or tokens on captured URLs.
- Only use this tool on publicly accessible pages or pages you own or have explicit authorization to inspect.
