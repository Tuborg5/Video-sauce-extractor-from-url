"""Unit tests for progressive HTTP header validation."""

import httpx
import pytest

from video_src_extractor.validator import validate_media_url


@pytest.mark.asyncio
async def test_validator_detects_bare_access_and_referer_requirement(fixture_server):
    base = fixture_server.base_url
    async with httpx.AsyncClient(timeout=5.0) as client:
        bare = await validate_media_url(
            f"{base}/media/main_720p.mp4",
            page_url=f"{base}/direct-mp4",
            frame_url=f"{base}/direct-mp4",
            user_agent="TestAgent/1.0",
            cookies=[],
            client=client,
            allow_private_networks=True,
        )
        assert bare.reachable is True
        assert bare.required_headers_label == "None"
        assert bare.size_bytes and bare.size_bytes > 500 * 1024

        protected_url = f"{base}/protected/video.mp4?token=sig_abc123&exp=9999999999"
        ref_out = await validate_media_url(
            protected_url,
            page_url=f"{base}/referer-protected",
            frame_url=f"{base}/referer-protected",
            user_agent="TestAgent/1.0",
            cookies=[],
            client=client,
            allow_private_networks=True,
        )
        assert ref_out.reachable is True
        assert f"Requires Referer: {base}/referer-protected" == ref_out.required_headers_label
        assert ref_out.required_headers_dict["Referer"] == f"{base}/referer-protected"
