"""Core Playwright-based Web Media Extraction & Network Inspection engine."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
from playwright.async_api import Response, TimeoutError as PlaywrightTimeoutError, async_playwright

from .dom import inspect_frame_dom, inspect_frame_thumbnails, trigger_playback_in_frame
from .drm import collect_eme_signals, detect_license_request, detect_page_restrictions, EME_OBSERVER_INIT_SCRIPT
from .filters import (
    MIN_PRIMARY_VIDEO_BYTES,
    classify_media_format,
    deduplicate_and_filter_sources,
    extract_resolution_from_url,
    format_dimensions,
    is_ad_url,
    is_manifest_format,
    is_stream_format,
    parse_total_size_bytes,
    should_block_request_url,
    should_skip_iframe_url,
)
from .manifests import ManifestAnalysis, parse_dash_manifest, parse_hls_manifest
from .models import (
    CapturedRequest,
    DomMediaCandidate,
    DrmSignal,
    ExtractionResult,
    ExtractionStatus,
    MediaFormat,
    MediaSource,
)
from .security import (
    MAX_MANIFEST_BYTES,
    MAX_THUMBNAIL_BYTES,
    SAFE_IMAGE_CONTENT_TYPES,
    UnsafeUrlError,
    is_safe_image_bytes,
    safe_async_fetch,
    same_origin,
    validate_safe_url,
    validate_safe_url_async,
)
from .validator import _build_cookie_header, validate_media_url

logger = logging.getLogger(__name__)

MAX_FRAMES = 25
MAX_CAPTURED_URLS = 500

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_HARDENED_CHROMIUM_ARGS: tuple[str, ...] = (
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-sync",
    "--disable-translate",
    "--disable-default-apps",
    "--disable-component-update",
    "--disable-gpu",
    "--disable-webgl",
    "--disable-3d-apis",
    "--mute-audio",
    "--no-first-run",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--disable-features=MediaRouter,DialMediaRouteProvider",
)


@dataclass
class ExtractionConfig:
    """Configuration options for a media extraction run."""

    timeout_seconds: float = 30.0
    interaction_wait_seconds: float = 4.0
    headless: bool = True
    verify_urls: bool = True
    user_agent: str | None = None
    capture_thumbnail: bool = False
    allow_private_networks: bool = False
    block_ads: bool = True
    strict_js_isolation: bool = False
    max_total_timeout_seconds: float | None = None


def _validate_target_url(url: str, *, allow_private_networks: bool = False) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid target URL (must start with http:// or https://): {url!r}")
    return validate_safe_url(cleaned, allow_private_networks=allow_private_networks)


async def _read_manifest_body(response: Response, captured: CapturedRequest) -> None:
    """Safely read text body of a manifest response (<5 MB) with timeout."""
    if captured.content_length is not None and captured.content_length > MAX_MANIFEST_BYTES:
        return
    try:
        body = await asyncio.wait_for(response.body(), timeout=5.0)
        if len(body) <= MAX_MANIFEST_BYTES:
            captured.body_text = body.decode("utf-8", errors="replace")
    except Exception:
        pass


async def _flush_tasks(tasks: list[asyncio.Task]) -> None:
    """Await any pending background tasks and clear the list."""
    if not tasks:
        return
    pending = [t for t in tasks if not t.done()]
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    tasks.clear()


def _analyze_manifest(url: str, fmt: MediaFormat, text: str) -> ManifestAnalysis:
    if fmt == MediaFormat.HLS:
        return parse_hls_manifest(text, url)
    if fmt == MediaFormat.DASH:
        return parse_dash_manifest(text, url)
    return ManifestAnalysis()


def _has_primary_candidate(
    captured: dict[str, CapturedRequest],
    dom_candidates: list[DomMediaCandidate],
) -> bool:
    """Return True if at least one non-ad, non-loop primary media or manifest is already found."""
    for url, req in captured.items():
        if is_ad_url(url):
            continue
        fmt = classify_media_format(url, req.content_type)
        if not fmt:
            continue
        if is_manifest_format(fmt):
            return True
        if not is_stream_format(fmt):
            if req.total_size_bytes is None or req.total_size_bytes >= MIN_PRIMARY_VIDEO_BYTES:
                return True

    for cand in dom_candidates:
        if cand.is_loop_background or is_ad_url(cand.url):
            continue
        fmt = classify_media_format(cand.url, cand.mime_type)
        if fmt and (is_manifest_format(fmt) or not is_stream_format(fmt)):
            return True

    return False


def _merge_drm_signals(existing: list[DrmSignal], incoming: list[DrmSignal]) -> None:
    seen = {(s.kind, s.detail) for s in existing}
    for sig in incoming:
        key = (sig.kind, sig.detail)
        if key not in seen:
            seen.add(key)
            existing.append(sig)


async def _capture_fallback_screenshot(page) -> bytes | None:
    """Capture a PNG screenshot of a visible <video> element or the viewport as fallback."""
    for frame in page.frames:
        if frame != page.main_frame and should_skip_iframe_url(frame.url):
            continue
        try:
            locator = frame.locator("video")
            count = min(await locator.count(), 3)
        except Exception:
            continue
        for idx in range(count):
            el = locator.nth(idx)
            try:
                if not await el.is_visible():
                    continue
                box = await el.bounding_box()
                if not box or box["width"] < 80 or box["height"] < 45:
                    continue
                return await el.screenshot(type="png", timeout=2500)
            except Exception:
                continue
    try:
        return await page.screenshot(type="png", full_page=False)
    except Exception:
        return None


async def _download_thumbnail_bytes(
    url: str,
    *,
    page_url: str,
    user_agent: str,
    cookies: list[dict],
    client: httpx.AsyncClient,
    allow_private_networks: bool = False,
) -> bytes | None:
    """Download a safe raster thumbnail image URL (up to 5 MB) with SSRF/redirect guards."""
    headers: dict[str, str] = {"User-Agent": user_agent, "Referer": page_url}
    try:
        resp = await safe_async_fetch(
            client,
            "GET",
            url,
            headers=headers,
            allow_private_networks=allow_private_networks,
            read_body=True,
            max_bytes=MAX_THUMBNAIL_BYTES,
            cookies=cookies,
            cookie_header_builder=_build_cookie_header,
        )
    except (httpx.HTTPError, UnsafeUrlError):
        return None
    if resp.exceeded_limit or resp.status_code != 200 or not resp.content:
        return None
    ct = ""
    for k, v in resp.headers.items():
        if k.lower() == "content-type":
            ct = v.split(";", 1)[0].strip().lower()
            break
    if ct and ct not in SAFE_IMAGE_CONTENT_TYPES:
        return None
    if not is_safe_image_bytes(resp.content):
        return None
    return resp.content


async def _wait_initial_load(
    page,
    primary_media_event: asyncio.Event,
    timeout_seconds: float,
) -> None:
    """Wait briefly for networkidle or early primary media discovery."""
    if primary_media_event.is_set() or timeout_seconds <= 0:
        return
    net_task = asyncio.create_task(
        page.wait_for_load_state("networkidle", timeout=int(timeout_seconds * 1000))
    )
    evt_task = asyncio.create_task(primary_media_event.wait())
    try:
        _, pending = await asyncio.wait(
            {net_task, evt_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    finally:
        # Consume any exception from net_task if it finished with PlaywrightTimeoutError
        if net_task.done() and not net_task.cancelled():
            net_task.exception()


async def _wait_for_media_event(
    primary_media_event: asyncio.Event,
    max_wait_seconds: float,
    *,
    grace_seconds: float = 0.35,
) -> None:
    """Wait up to max_wait_seconds for primary_media_event, then allow a short grace window."""
    if max_wait_seconds <= 0:
        return
    try:
        await asyncio.wait_for(primary_media_event.wait(), timeout=max_wait_seconds)
        if grace_seconds > 0:
            await asyncio.sleep(grace_seconds)
    except asyncio.TimeoutError:
        pass


async def extract_media_async(
    target_url: str,
    config: ExtractionConfig | None = None,
) -> ExtractionResult:
    """
    Execute the 4-stage Web Media Extraction & Network Inspection workflow on target_url.
    """
    cfg = config or ExtractionConfig()
    try:
        clean_url = _validate_target_url(
            target_url, allow_private_networks=cfg.allow_private_networks
        )
    except (ValueError, UnsafeUrlError) as exc:
        return ExtractionResult(
            target_url=target_url,
            status=ExtractionStatus.NO_VIDEO_FOUND,
            error=str(exc),
            notes=[str(exc)],
        )

    user_agent = cfg.user_agent or DEFAULT_USER_AGENT
    captured_by_url: dict[str, CapturedRequest] = {}
    dom_candidates: list[DomMediaCandidate] = []
    blob_urls: list[str] = []
    thumbnail_urls: list[str] = []
    drm_signals: list[DrmSignal] = []
    notes: list[str] = []
    pending_tasks: list[asyncio.Task] = []
    cookies: list[dict] = []
    clean_page_title: str | None = None
    fallback_screenshot: bytes | None = None
    early_result: ExtractionResult | None = None

    overall_timeout = cfg.max_total_timeout_seconds or max(cfg.timeout_seconds * 2.5, 45.0)

    async def _run_browser_session() -> None:
        nonlocal cookies, clean_page_title, fallback_screenshot, early_result

        launch_args = list(_HARDENED_CHROMIUM_ARGS)
        if cfg.strict_js_isolation:
            launch_args.append("--js-flags=--jitless")

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=cfg.headless, args=launch_args)
            try:
                context = await browser.new_context(
                    user_agent=user_agent,
                    viewport={"width": 1280, "height": 800},
                    accept_downloads=False,
                    service_workers="block",
                    permissions=[],
                    ignore_https_errors=False,
                    bypass_csp=False,
                )
                await context.add_init_script(EME_OBSERVER_INIT_SCRIPT)
                page = await context.new_page()

                host_safety_cache: dict[str, bool] = {}
                primary_media_event = asyncio.Event()
                triggering_active = False

                async def _close_unwanted_page(unwanted) -> None:
                    try:
                        await unwanted.close()
                    except Exception:
                        pass

                def _on_popup(popup) -> None:
                    asyncio.create_task(_close_unwanted_page(popup))

                def _on_context_page(new_page) -> None:
                    if new_page != page:
                        asyncio.create_task(_close_unwanted_page(new_page))

                page.on("popup", _on_popup)
                context.on("page", _on_context_page)

                async def _safe_abort(route, reason: str = "blockedbyclient") -> None:
                    try:
                        await route.abort(reason)
                    except Exception:
                        pass

                async def _safe_continue(route) -> None:
                    try:
                        await route.continue_()
                    except Exception:
                        pass

                async def _route_handler(route) -> None:
                    request = route.request
                    req_url = request.url
                    scheme = urlparse(req_url).scheme.lower()
                    if scheme in ("blob", "data"):
                        await _safe_continue(route)
                        return
                    if scheme not in ("http", "https"):
                        await _safe_abort(route, "blockedbyclient")
                        return

                    try:
                        await validate_safe_url_async(
                            req_url,
                            allow_private_networks=cfg.allow_private_networks,
                            host_cache=host_safety_cache,
                        )
                    except UnsafeUrlError:
                        await _safe_abort(route, "blockedbyclient")
                        return

                    if triggering_active and request.is_navigation_request():
                        try:
                            if request.frame == page.main_frame:
                                current_page_url = page.url or clean_url
                                if not same_origin(req_url, current_page_url):
                                    await _safe_abort(route, "aborted")
                                    return
                        except Exception:
                            pass

                    if cfg.block_ads and should_block_request_url(
                        req_url,
                        request.resource_type,
                        capture_thumbnail=cfg.capture_thumbnail,
                    ):
                        await _safe_abort(route, "blockedbyclient")
                        return

                    await _safe_continue(route)

                await context.route("**/*", _route_handler)

                def on_request(request) -> None:
                    sig = detect_license_request(request.url, None)
                    if sig:
                        _merge_drm_signals(drm_signals, [sig])
                        primary_media_event.set()

                def on_response(response: Response) -> None:
                    url = response.url
                    headers = {k.lower(): v for k, v in response.headers.items()}
                    ct = headers.get("content-type")

                    sig = detect_license_request(url, ct)
                    if sig:
                        _merge_drm_signals(drm_signals, [sig])
                        primary_media_event.set()

                    req_method = response.request.method.upper()
                    if req_method in ("OPTIONS", "HEAD") or response.status == 204 or response.status >= 400:
                        return

                    fmt = classify_media_format(
                        url,
                        ct,
                        content_disposition=headers.get("content-disposition"),
                        resource_type=response.request.resource_type,
                    )
                    if fmt is None:
                        return

                    if url not in captured_by_url and len(captured_by_url) >= MAX_CAPTURED_URLS:
                        return

                    try:
                        frame_url = response.frame.url
                    except Exception:
                        frame_url = None

                    total_size = parse_total_size_bytes(headers)
                    cl_header = headers.get("content-length")
                    content_length = int(cl_header) if cl_header and cl_header.isdigit() else None

                    existing = captured_by_url.get(url)
                    if existing is None:
                        req_headers = dict(response.request.headers)
                        captured = CapturedRequest(
                            url=url,
                            method=req_method,
                            resource_type=response.request.resource_type,
                            request_headers=req_headers,
                            frame_url=frame_url,
                            status=response.status,
                            response_headers=headers,
                            content_type=ct,
                            content_length=content_length,
                            total_size_bytes=total_size,
                        )
                        captured_by_url[url] = captured
                    else:
                        captured = existing
                        if captured.total_size_bytes is None and total_size is not None:
                            captured.total_size_bytes = total_size
                        if captured.content_type is None and ct is not None:
                            captured.content_type = ct

                    if (
                        is_manifest_format(fmt)
                        and captured.body_text is None
                        and response.status in (200, 206)
                        and (total_size is None or total_size <= MAX_MANIFEST_BYTES)
                    ):
                        task = asyncio.create_task(_read_manifest_body(response, captured))
                        pending_tasks.append(task)

                    if not is_ad_url(url):
                        if is_manifest_format(fmt) or (
                            not is_stream_format(fmt)
                            and (total_size is None or total_size >= MIN_PRIMARY_VIDEO_BYTES)
                        ):
                            primary_media_event.set()

                page.on("request", on_request)
                page.on("response", on_response)

                logger.info("Navigating to %s", clean_url)
                main_response = await page.goto(
                    clean_url,
                    wait_until="domcontentloaded",
                    timeout=int(cfg.timeout_seconds * 1000),
                )
                await _wait_initial_load(
                    page,
                    primary_media_event,
                    min(1.5, cfg.timeout_seconds),
                )

                # Check HTTP status, paywall, and CAPTCHA restrictions
                main_status = main_response.status if main_response else None
                try:
                    page_title = await page.title()
                except Exception:
                    page_title = ""
                clean_page_title = page_title.strip() or None
                try:
                    body_text = await page.inner_text("body")
                except Exception:
                    body_text = ""
                try:
                    html = await page.content()
                except Exception:
                    html = ""

                page_restrictions = detect_page_restrictions(main_status, page_title, body_text, html)
                if page_restrictions:
                    _merge_drm_signals(drm_signals, page_restrictions)
                    if any(s.kind == "captcha" for s in page_restrictions):
                        notes.append(page_restrictions[0].detail)
                        early_result = ExtractionResult(
                            target_url=clean_url,
                            status=ExtractionStatus.NO_VIDEO_FOUND,
                            drm_signals=drm_signals,
                            notes=notes,
                            page_title=clean_page_title,
                        )
                        return
                    if any(s.kind == "paywall" for s in page_restrictions):
                        early_result = ExtractionResult(
                            target_url=clean_url,
                            status=ExtractionStatus.FAILED_DRM_PROTECTED,
                            drm_signals=drm_signals,
                            notes=[s.detail for s in page_restrictions],
                            page_title=clean_page_title,
                        )
                        return

                # Step 1: Static & DOM Inspection across main frame and loaded child frames
                async def _scan_all_frames() -> None:
                    for frame in page.frames[:MAX_FRAMES]:
                        is_main = frame == page.main_frame
                        if not is_main and should_skip_iframe_url(frame.url):
                            continue
                        cands, blobs, _ = await inspect_frame_dom(frame, is_main_frame=is_main)
                        dom_candidates.extend(cands)
                        for b in blobs:
                            if b not in blob_urls:
                                blob_urls.append(b)
                        thumbs = await inspect_frame_thumbnails(frame, is_main_frame=is_main)
                        for t_url in thumbs:
                            if t_url not in thumbnail_urls:
                                thumbnail_urls.append(t_url)

                await _scan_all_frames()
                await _flush_tasks(pending_tasks)

                # Check EME and already-captured manifest DRM early
                _merge_drm_signals(drm_signals, await collect_eme_signals(page))
                for cap in captured_by_url.values():
                    fmt = classify_media_format(
                        cap.url,
                        cap.content_type,
                        content_disposition=cap.response_headers.get("content-disposition"),
                        resource_type=cap.resource_type,
                    )
                    if fmt and is_manifest_format(fmt) and cap.body_text:
                        analysis = _analyze_manifest(cap.url, fmt, cap.body_text)
                        _merge_drm_signals(drm_signals, analysis.drm_signals)

                if any(s.kind in ("eme", "hls_drm", "dash_drm", "license_request", "paywall") for s in drm_signals):
                    early_result = ExtractionResult(
                        target_url=clean_url,
                        status=ExtractionStatus.FAILED_DRM_PROTECTED,
                        drm_signals=drm_signals,
                        blob_urls_detected=blob_urls,
                        notes=[s.detail for s in drm_signals],
                        page_title=clean_page_title,
                        thumbnail_url=thumbnail_urls[0] if thumbnail_urls else None,
                    )
                    return

                # Step 3: Playback Triggering (if no primary non-blob media found initially)
                if not _has_primary_candidate(captured_by_url, dom_candidates):
                    logger.info("No primary media found initially; triggering playback.")
                    primary_media_event.clear()
                    wait_seconds = max(cfg.interaction_wait_seconds, 0.5)
                    triggering_active = True
                    try:
                        triggered = await trigger_playback_in_frame(page.main_frame)

                        for frame in page.frames[:MAX_FRAMES]:
                            if frame == page.main_frame or should_skip_iframe_url(frame.url):
                                continue
                            if await trigger_playback_in_frame(frame):
                                triggered = True

                        await _wait_for_media_event(primary_media_event, wait_seconds)

                        # Re-scan frames in case clicking injected new <video> or <iframe>
                        prev_frame_urls = {f.url for f in page.frames[:MAX_FRAMES]}
                        await _scan_all_frames()
                        if not _has_primary_candidate(captured_by_url, dom_candidates):
                            # Click inside any newly added non-ad child frames
                            for frame in page.frames[:MAX_FRAMES]:
                                if frame == page.main_frame or should_skip_iframe_url(frame.url):
                                    continue
                                if frame.url not in prev_frame_urls or not triggered:
                                    primary_media_event.clear()
                                    if await trigger_playback_in_frame(frame):
                                        await _wait_for_media_event(primary_media_event, wait_seconds)
                                        await _scan_all_frames()
                                        if _has_primary_candidate(captured_by_url, dom_candidates):
                                            break
                    finally:
                        triggering_active = False

                    _merge_drm_signals(drm_signals, await collect_eme_signals(page))

                await _flush_tasks(pending_tasks)
                if cfg.capture_thumbnail and (captured_by_url or dom_candidates or blob_urls):
                    fallback_screenshot = await _capture_fallback_screenshot(page)
                cookies = await context.cookies()
            finally:
                try:
                    await browser.close()
                except Exception:
                    pass

    try:
        await asyncio.wait_for(_run_browser_session(), timeout=overall_timeout)
    except asyncio.TimeoutError:
        logger.warning("Extraction timed out after %.1fs for %s", overall_timeout, clean_url)
        return ExtractionResult(
            target_url=clean_url,
            status=ExtractionStatus.NO_VIDEO_FOUND,
            drm_signals=drm_signals,
            blob_urls_detected=blob_urls,
            error=f"Extraction timed out after {overall_timeout:.1f}s",
            notes=[f"Extraction timed out after {overall_timeout:.1f}s"],
            page_title=clean_page_title,
        )
    except Exception as exc:
        logger.exception("Extraction error for %s", clean_url)
        return ExtractionResult(
            target_url=clean_url,
            status=ExtractionStatus.NO_VIDEO_FOUND,
            drm_signals=drm_signals,
            blob_urls_detected=blob_urls,
            error=str(exc),
            notes=[f"Navigation/extraction error: {exc}"],
        )

    if early_result is not None:
        return early_result

    # Step 4: Manifest Analysis, Deduplication, Filtering, and Validation
    manifest_analyses: dict[str, ManifestAnalysis] = {}
    variant_urls: set[str] = set()

    for cap in captured_by_url.values():
        fmt = classify_media_format(
            cap.url,
            cap.content_type,
            content_disposition=cap.response_headers.get("content-disposition"),
            resource_type=cap.resource_type,
        )
        if fmt and is_manifest_format(fmt) and cap.body_text:
            analysis = _analyze_manifest(cap.url, fmt, cap.body_text)
            manifest_analyses[cap.url] = analysis
            _merge_drm_signals(drm_signals, analysis.drm_signals)
            variant_urls.update(analysis.variant_urls)
            if analysis.encryption_note:
                notes.append(analysis.encryption_note)

    primary_thumbnail_url = thumbnail_urls[0] if thumbnail_urls else None
    if primary_thumbnail_url is None:
        for cand in dom_candidates:
            if cand.poster and cand.poster.startswith(("http://", "https://")) and not cand.is_loop_background:
                primary_thumbnail_url = cand.poster
                break

    if any(s.kind in ("eme", "hls_drm", "dash_drm", "license_request", "paywall") for s in drm_signals):
        return ExtractionResult(
            target_url=clean_url,
            status=ExtractionStatus.FAILED_DRM_PROTECTED,
            drm_signals=drm_signals,
            blob_urls_detected=blob_urls,
            notes=[s.detail for s in drm_signals],
            page_title=clean_page_title,
            thumbnail_url=primary_thumbnail_url,
        )

    raw_sources: list[MediaSource] = []

    for cap in captured_by_url.values():
        fmt = classify_media_format(
            cap.url,
            cap.content_type,
            content_disposition=cap.response_headers.get("content-disposition"),
            resource_type=cap.resource_type,
        )
        if fmt is None:
            continue
        analysis = manifest_analyses.get(cap.url)
        resolution = (
            (analysis.max_resolution if analysis and analysis.max_resolution else None)
            or extract_resolution_from_url(cap.url)
            or "Unknown"
        )
        raw_sources.append(
            MediaSource(
                url=cap.url,
                media_format=fmt,
                resolution=resolution,
                size_bytes=cap.total_size_bytes,
                is_stream=is_stream_format(fmt),
                discovery_source="network",
                frame_url=cap.frame_url,
                is_variant_playlist=cap.url in variant_urls,
            )
        )

    for cand in dom_candidates:
        fmt = classify_media_format(cand.url, cand.mime_type)
        if fmt is None:
            continue
        resolution = (
            format_dimensions(cand.width, cand.height)
            or extract_resolution_from_url(cand.url)
            or "Unknown"
        )
        raw_sources.append(
            MediaSource(
                url=cand.url,
                media_format=fmt,
                resolution=resolution,
                size_bytes=None,
                is_stream=is_stream_format(fmt),
                discovery_source=f"dom:{cand.source_kind}",
                is_fallback_candidate=cand.is_loop_background,
                frame_url=cand.frame_url,
                is_variant_playlist=cand.url in variant_urls,
            )
        )

    filtered_sources, filter_notes = deduplicate_and_filter_sources(
        raw_sources, variant_playlist_urls=variant_urls
    )
    notes.extend(filter_notes)

    if cfg.verify_urls and filtered_sources:
        verified_sources: list[MediaSource] = []
        sem = asyncio.Semaphore(4)

        async def _validate_one(src: MediaSource, client: httpx.AsyncClient):
            is_man = is_manifest_format(src.media_format)
            obs_headers = (
                captured_by_url[src.url].request_headers
                if src.url in captured_by_url
                else None
            )
            async with sem:
                outcome = await validate_media_url(
                    src.url,
                    page_url=clean_url,
                    frame_url=src.frame_url,
                    user_agent=user_agent,
                    cookies=cookies,
                    client=client,
                    is_manifest=is_man,
                    allow_private_networks=cfg.allow_private_networks,
                    observed_headers=obs_headers,
                )
            return src, is_man, outcome

        async with httpx.AsyncClient(timeout=min(cfg.timeout_seconds, 15.0)) as client:
            outcomes = await asyncio.gather(
                *(_validate_one(src, client) for src in filtered_sources)
            )

            for src, is_man, outcome in outcomes:
                if outcome.reachable:
                    src.required_headers = outcome.required_headers_label
                    src.required_headers_dict = outcome.required_headers_dict
                    src.requires_cookies = outcome.requires_cookies
                    if src.size_bytes is None and outcome.size_bytes is not None:
                        src.size_bytes = outcome.size_bytes

                    # If we fetched manifest text during validation (e.g. DOM-only .m3u8/.mpd), analyze it
                    if is_man and outcome.manifest_text and src.url not in manifest_analyses:
                        analysis = _analyze_manifest(src.url, src.media_format, outcome.manifest_text)
                        manifest_analyses[src.url] = analysis
                        _merge_drm_signals(drm_signals, analysis.drm_signals)
                        variant_urls.update(analysis.variant_urls)
                        if analysis.max_resolution and src.resolution == "Unknown":
                            src.resolution = analysis.max_resolution
                        if analysis.encryption_note:
                            notes.append(analysis.encryption_note)

                    verified_sources.append(src)
                else:
                    if "network" in src.discovery_source:
                        # Network capture proved the browser loaded it; keep with explanatory header note
                        if outcome.status_code in (401, 403):
                            ref = src.frame_url or clean_url
                            src.required_headers = f"Requires Session Cookies & Referer: {ref} (HTTP {outcome.status_code} on external probe)"
                            src.required_headers_dict = {"Referer": ref, "User-Agent": user_agent}
                            src.requires_cookies = True
                        elif outcome.status_code is not None:
                            notes.append(
                                f"External validation for {src.url} returned HTTP {outcome.status_code}; keeping browser-captured URL."
                            )
                        verified_sources.append(src)
                    else:
                        notes.append(
                            f"Dropped unreachable DOM candidate {src.url} (HTTP {outcome.status_code or 'error'})."
                        )

        if any(s.kind in ("eme", "hls_drm", "dash_drm", "license_request", "paywall") for s in drm_signals):
            return ExtractionResult(
                target_url=clean_url,
                status=ExtractionStatus.FAILED_DRM_PROTECTED,
                drm_signals=drm_signals,
                blob_urls_detected=blob_urls,
                notes=[s.detail for s in drm_signals],
                page_title=clean_page_title,
                thumbnail_url=primary_thumbnail_url,
            )

        filtered_sources, post_notes = deduplicate_and_filter_sources(
            verified_sources, variant_playlist_urls=variant_urls
        )
        for n in post_notes:
            if n not in notes:
                notes.append(n)

    thumbnail_bytes: bytes | None = None
    if cfg.capture_thumbnail:
        if primary_thumbnail_url:
            async with httpx.AsyncClient(timeout=min(cfg.timeout_seconds, 10.0)) as thumb_client:
                for cand_thumb in thumbnail_urls or [primary_thumbnail_url]:
                    downloaded = await _download_thumbnail_bytes(
                        cand_thumb,
                        page_url=clean_url,
                        user_agent=user_agent,
                        cookies=cookies,
                        client=thumb_client,
                        allow_private_networks=cfg.allow_private_networks,
                    )
                    if downloaded:
                        thumbnail_bytes = downloaded
                        primary_thumbnail_url = cand_thumb
                        break
        if thumbnail_bytes is None and fallback_screenshot is not None and filtered_sources:
            thumbnail_bytes = fallback_screenshot

    if blob_urls and not filtered_sources:
        notes.append(
            "DOM uses a blob: URL, but no underlying .m3u8, .mpd, or video segment requests were captured."
        )

    if not filtered_sources:
        status = ExtractionStatus.NO_VIDEO_FOUND
    elif any(not s.is_stream for s in filtered_sources):
        status = ExtractionStatus.SUCCESS
    else:
        status = ExtractionStatus.PARTIAL_STREAM_ONLY

    return ExtractionResult(
        target_url=clean_url,
        status=status,
        sources=filtered_sources,
        drm_signals=drm_signals,
        blob_urls_detected=blob_urls,
        notes=notes,
        page_title=clean_page_title,
        thumbnail_url=primary_thumbnail_url,
        thumbnail_bytes=thumbnail_bytes,
    )


def extract_media(target_url: str, config: ExtractionConfig | None = None) -> ExtractionResult:
    """Synchronous wrapper around extract_media_async."""
    return asyncio.run(extract_media_async(target_url, config=config))
