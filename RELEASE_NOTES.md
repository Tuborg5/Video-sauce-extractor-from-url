  Release Notes - video-src-extractor v0.2.0
    Release Date: December 12, 2026

    Overview
    Version 0.2.0 introduces a modern PyQt6 desktop GUI and automatic video thumbnail extraction while preserving full compatibility with the existing CLI and Python library.

    What's New in v0.2.0

    Desktop GUI
    - Added a dark-themed PyQt6 desktop interface launched via `video-src-extractor-gui` or `video-src-extractor --gui` (optionally pre-filling a URL).
    - Simple URL bar with Extract and Clear buttons, background worker execution so the UI stays responsive, and a status badge (Ready, Scanning, Success, Partial (Stream Only), Failed
    (DRM/Protected), No Video Found).
    - Added checkbox controls for:
      * Verify URLs & Headers
      * Show Browser Window
      * Extended Wait (5s)
      * Capture Thumbnail
      * JSON Output
    - Interactive Detected Sources list with format, resolution, and header chips, one-click Copy URL buttons, and quick-copy yt-dlp / ffmpeg buttons for segmented streams.
    - Full Report tab with live Markdown / JSON switching, Copy Report, and Save Report.

    Video Thumbnail Extraction
    - Added automatic page title and thumbnail extraction (`<video poster>`, JSON-LD `VideoObject.thumbnailUrl`, `og:image`, and `twitter:image`).
    - Added automatic Playwright `<video>` element / viewport screenshot fallback when no poster or meta thumbnail is declared.
    - Added a rounded 16:9 thumbnail preview card in the GUI with a resolution/format badge.
    - JSON report serialization cleanly excludes raw binary thumbnail bytes while preserving `thumbnail_url` and `page_title`.

    Requirements
    - Python >= 3.10
    - playwright >= 1.48 (with Chromium installed via `playwright install chromium`)
    - httpx >= 0.27
    - PyQt6 >= 6.6

    Legal Notice & Acceptable Use
    - Authorized & Public Access Only: Use this software only on publicly accessible pages or pages and media assets you own or have explicit authorization to inspect.
    - No DRM Circumvention: This tool does not bypass DRM, paywalls, authentication gates, or CAPTCHA challenges and halts immediately when protected media is detected.
    - Copyright & Intellectual Property: Identifying a media URL does not grant permission to download, copy, or redistribute copyrighted content.
    - No Warranty: Provided "AS IS" without warranty of any kind.

