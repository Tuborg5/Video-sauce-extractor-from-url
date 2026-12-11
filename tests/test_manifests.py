"""Unit tests for HLS (.m3u8) and DASH (.mpd) manifest parsers."""

from video_src_extractor.manifests import parse_dash_manifest, parse_hls_manifest


def test_parse_hls_master_playlist_resolutions_and_variants():
    m3u8 = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=1500000,RESOLUTION=854x480
480p/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1280x720
720p/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=6000000,RESOLUTION=1920x1080
https://cdn.example.com/1080p/index.m3u8?token=xyz
"""
    analysis = parse_hls_manifest(m3u8, "https://cdn.example.com/video/master.m3u8")
    assert analysis.is_master_playlist is True
    assert analysis.drm_signals == []
    assert analysis.max_resolution is not None
    assert "1080p (1920x1080)" in analysis.max_resolution
    assert "480p, 720p, 1080p" in analysis.max_resolution
    assert "https://cdn.example.com/video/480p/index.m3u8" in analysis.variant_urls
    assert "https://cdn.example.com/1080p/index.m3u8?token=xyz" in analysis.variant_urls


def test_parse_hls_detects_fairplay_and_sample_aes_drm():
    fairplay = """#EXTM3U
#EXT-X-SESSION-KEY:METHOD=SAMPLE-AES,URI="skd://key",KEYFORMAT="com.apple.streamingkeydelivery"
"""
    analysis = parse_hls_manifest(fairplay, "https://cdn.example.com/master.m3u8")
    assert len(analysis.drm_signals) == 1
    assert analysis.drm_signals[0].kind == "hls_drm"
    assert "FairPlay" in analysis.drm_signals[0].detail


def test_parse_hls_aes128_is_not_flagged_as_drm():
    aes = """#EXTM3U
#EXT-X-KEY:METHOD=AES-128,URI="https://cdn.example.com/key.bin"
#EXTINF:6.0,
seg1.ts
"""
    analysis = parse_hls_manifest(aes, "https://cdn.example.com/index.m3u8")
    assert analysis.drm_signals == []
    assert analysis.encryption_note is not None


def test_parse_dash_manifest_resolutions_and_widevine_drm():
    mpd_clean = """<?xml version="1.0"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011">
  <Period>
    <AdaptationSet>
      <Representation width="1280" height="720" bandwidth="2500000"/>
      <Representation width="3840" height="2160" bandwidth="12000000"/>
    </AdaptationSet>
  </Period>
</MPD>"""
    clean = parse_dash_manifest(mpd_clean, "https://cdn.example.com/manifest.mpd")
    assert clean.drm_signals == []
    assert clean.max_resolution is not None
    assert "2160p (3840x2160)" in clean.max_resolution

    mpd_drm = """<?xml version="1.0"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011">
  <Period>
    <AdaptationSet>
      <ContentProtection schemeIdUri="urn:mpeg:dash:mp4protection:2011" value="cenc"/>
      <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"/>
      <Representation width="1920" height="1080" bandwidth="5000000"/>
    </AdaptationSet>
  </Period>
</MPD>"""
    drm = parse_dash_manifest(mpd_drm, "https://cdn.example.com/drm.mpd")
    assert len(drm.drm_signals) == 1
    assert drm.drm_signals[0].kind == "dash_drm"
    assert "Widevine" in drm.drm_signals[0].detail
