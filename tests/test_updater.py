"""Offline unit and GUI integration tests for the GitHub Releases self-updater."""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from video_src_extractor import __version__
from video_src_extractor.gui import MainWindow
from video_src_extractor.updater import (
    WINDOWS_ASSET_NAME,
    WINDOWS_CHECKSUM_ASSET_NAME,
    UpdateError,
    UpdateInfo,
    build_windows_updater_script,
    check_for_updates,
    download_and_verify_update,
    is_newer_version,
    parse_sha256_text,
    parse_version,
    stage_update_zip,
)


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    import io

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_version_parsing_and_comparison():
    assert parse_version("v0.5.0") == ((0, 5, 0), False, "")
    assert parse_version("0.6.0-rc1") == ((0, 6, 0), True, "rc1")

    assert is_newer_version("v0.5", "0.5.0") is False
    assert is_newer_version("v0.5.0", "0.5.0") is False
    assert is_newer_version("v0.5.1", "0.5.0") is True
    assert is_newer_version("v0.10.0", "0.5.0") is True
    assert is_newer_version("v0.6.0", "0.6.0-rc1") is True
    assert is_newer_version("v0.6.0-rc1", "0.6.0") is False
    assert is_newer_version("not-a-version", "0.5.0") is False

    with pytest.raises(ValueError):
        parse_version("invalid")


def test_check_for_updates_mocked_github():
    payload = {
        "tag_name": "v0.6.0",
        "html_url": "https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/tag/v0.6.0",
        "body": "Release notes here",
        "assets": [
            {
                "name": WINDOWS_ASSET_NAME,
                "browser_download_url": f"https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/download/v0.6.0/{WINDOWS_ASSET_NAME}",
                "size": 12345,
            },
            {
                "name": WINDOWS_CHECKSUM_ASSET_NAME,
                "browser_download_url": f"https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/download/v0.6.0/{WINDOWS_CHECKSUM_ASSET_NAME}",
                "size": 98,
            },
        ],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.github.com"
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        info = check_for_updates(current_version="0.5.0", client=client)
        assert info.is_update_available is True
        assert info.latest_version == "0.6.0"
        assert info.tag_name == "v0.6.0"
        assert info.asset_size_bytes == 12345
        assert info.download_url is not None
        assert info.checksum_url is not None

        same_info = check_for_updates(current_version="0.6.0", client=client)
        assert same_info.is_update_available is False

    # Reject non-GitHub asset URLs
    bad_payload = dict(payload)
    bad_payload["assets"] = [
        {
            "name": WINDOWS_ASSET_NAME,
            "browser_download_url": "https://evil.example.com/payload.zip",
            "size": 100,
        }
    ]
    with httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json=bad_payload))
    ) as bad_client:
        with pytest.raises(UpdateError, match="Untrusted update host"):
            check_for_updates(current_version="0.5.0", client=bad_client)


def test_download_and_verify_update_security_and_checksums(tmp_path: Path):
    good_zip = _make_zip_bytes(
        {
            "VideoSourceExtractor.exe": b"MZ-fake-exe",
            "_internal/data.txt": b"hello",
        }
    )
    good_sha = hashlib.sha256(good_zip).hexdigest()
    assert parse_sha256_text(f"{good_sha.upper()}  {WINDOWS_ASSET_NAME}\n") == good_sha

    info = UpdateInfo(
        current_version="0.5.0",
        latest_version="0.6.0",
        tag_name="v0.6.0",
        release_url="https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/tag/v0.6.0",
        release_notes="",
        download_url="https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/download/v0.6.0/VideoSourceExtractor-windows.zip",
        checksum_url="https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/download/v0.6.0/VideoSourceExtractor-windows.zip.sha256",
        asset_size_bytes=len(good_zip),
        is_update_available=True,
    )

    def ok_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "objects.githubusercontent.com":
            return httpx.Response(200, text=f"{good_sha}  {WINDOWS_ASSET_NAME}\n")
        if request.url.host == "release-assets.githubusercontent.com":
            return httpx.Response(
                200,
                content=good_zip,
                headers={"Content-Length": str(len(good_zip))},
            )
        if str(request.url).endswith(".sha256"):
            return httpx.Response(
                302,
                headers={"Location": "https://objects.githubusercontent.com/checksums/release.sha256"},
            )
        return httpx.Response(
            302,
            headers={"Location": "https://release-assets.githubusercontent.com/app/update.zip"},
        )

    progress_calls: list[tuple[int, int]] = []
    with httpx.Client(transport=httpx.MockTransport(ok_handler)) as client:
        dest = download_and_verify_update(
            info,
            dest_dir=tmp_path / "ok",
            progress_cb=lambda d, t: progress_calls.append((d, t)),
            client=client,
        )
    assert dest.is_file()
    assert progress_calls and progress_calls[-1] == (len(good_zip), len(good_zip))

    # Mismatched SHA-256 deletes downloaded zip and raises UpdateError
    wrong_sha = "0" * 64

    def mismatch_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith(".sha256"):
            return httpx.Response(200, text=f"{wrong_sha}  {WINDOWS_ASSET_NAME}\n")
        return httpx.Response(200, content=good_zip)

    bad_dir = tmp_path / "bad_sha"
    with httpx.Client(transport=httpx.MockTransport(mismatch_handler)) as client:
        with pytest.raises(UpdateError, match="SHA-256 verification failed"):
            download_and_verify_update(info, dest_dir=bad_dir, client=client)
    assert not (bad_dir / WINDOWS_ASSET_NAME).exists()

    # Zip Slip traversal rejected
    slip_zip = _make_zip_bytes(
        {
            "VideoSourceExtractor.exe": b"MZ",
            "../evil.exe": b"evil",
        }
    )
    slip_sha = hashlib.sha256(slip_zip).hexdigest()

    def slip_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith(".sha256"):
            return httpx.Response(200, text=slip_sha)
        return httpx.Response(200, content=slip_zip)

    slip_dir = tmp_path / "slip"
    with httpx.Client(transport=httpx.MockTransport(slip_handler)) as client:
        with pytest.raises(UpdateError, match="Path traversal"):
            download_and_verify_update(info, dest_dir=slip_dir, client=client)
    assert not (slip_dir / WINDOWS_ASSET_NAME).exists()

    # Missing VideoSourceExtractor.exe rejected
    no_exe_zip = _make_zip_bytes({"readme.txt": b"no exe"})
    no_exe_sha = hashlib.sha256(no_exe_zip).hexdigest()

    def no_exe_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith(".sha256"):
            return httpx.Response(200, text=no_exe_sha)
        return httpx.Response(200, content=no_exe_zip)

    with httpx.Client(transport=httpx.MockTransport(no_exe_handler)) as client:
        with pytest.raises(UpdateError, match="VideoSourceExtractor.exe"):
            download_and_verify_update(info, dest_dir=tmp_path / "no_exe", client=client)

    # Missing checksum URL rejected
    no_chk_info = UpdateInfo(**{**info.__dict__, "checksum_url": None})
    with pytest.raises(UpdateError, match="missing"):
        download_and_verify_update(no_chk_info, dest_dir=tmp_path / "no_chk")


def test_stage_update_zip_and_windows_script_builder(tmp_path: Path):
    # Flat archive
    flat_zip = tmp_path / "flat.zip"
    flat_zip.write_bytes(
        _make_zip_bytes({"VideoSourceExtractor.exe": b"exe-bytes", "sub/file.txt": b"data"})
    )
    flat_stage = stage_update_zip(flat_zip, tmp_path / "stage_flat")
    assert (flat_stage / "VideoSourceExtractor.exe").read_bytes() == b"exe-bytes"
    assert (flat_stage / "sub" / "file.txt").read_bytes() == b"data"

    # Single nested folder archive
    nested_zip = tmp_path / "nested.zip"
    nested_zip.write_bytes(
        _make_zip_bytes(
            {
                "VideoSourceExtractor/VideoSourceExtractor.exe": b"nested-exe",
                "VideoSourceExtractor/lib.dll": b"dll",
            }
        )
    )
    nested_stage = stage_update_zip(nested_zip, tmp_path / "stage_nested")
    assert nested_stage.name == "VideoSourceExtractor"
    assert (nested_stage / "VideoSourceExtractor.exe").read_bytes() == b"nested-exe"

    # Script generation escapes single quotes and uses robocopy /MIR + Wait-Process + Start-Process
    app_dir = Path("C:/Users/O'Brien/AppData/Local/VideoSourceExtractor")
    script = build_windows_updater_script(
        app_pid=4242,
        stage_dir=nested_stage,
        app_dir=app_dir,
        work_dir=tmp_path / "work",
    )
    assert "Wait-Process -Id $appPid" in script
    assert "$appPid = 4242" in script
    assert "O''Brien" in script
    assert "robocopy $stageDir $appDir /MIR" in script
    assert "$LASTEXITCODE -ge 8" in script
    assert "Start-Process -FilePath $exePath" in script


def test_mainwindow_update_settings_and_sidebar_badge(qapp, tmp_path: Path):
    db_path = tmp_path / "lib.sqlite3"
    win = MainWindow(library_db_path=db_path, check_updates_on_startup=False)
    try:
        assert f"v{__version__}" in win.version_label.text()
        assert win.auto_update_checkbox.isChecked() is True
        assert win.update_available_btn.isVisible() is False
        assert win.install_update_btn.isVisible() is False

        # Toggle auto-update persists to settings.json next to DB
        win.auto_update_checkbox.setChecked(False)
        qapp.processEvents()
        settings_file = tmp_path / "settings.json"
        assert settings_file.is_file()
        assert json.loads(settings_file.read_text(encoding="utf-8"))["auto_check_updates"] is False

        # Simulate update check completing with a newer release
        win._on_update_check_completed(
            UpdateInfo(
                current_version=__version__,
                latest_version="9.9.9",
                tag_name="v9.9.9",
                release_url="https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/tag/v9.9.9",
                release_notes="",
                download_url="https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/download/v9.9.9/VideoSourceExtractor-windows.zip",
                checksum_url="https://github.com/Tuborg5/Video-sauce-extractor-from-url/releases/download/v9.9.9/VideoSourceExtractor-windows.zip.sha256",
                asset_size_bytes=1024,
                is_update_available=True,
            )
        )
        win.show()
        qapp.processEvents()

        assert win.update_available_btn.isVisible() is True
        assert "9.9.9" in win.update_available_btn.text()
        assert win.install_update_btn.isHidden() is False
        assert "9.9.9" in win.update_status_label.text()

        # Clicking sidebar update badge jumps to Settings page where install button is visible
        win.update_available_btn.click()
        qapp.processEvents()
        assert win.main_stack.currentIndex() == MainWindow.PAGE_SETTINGS
        assert win.settings_tab_btn.isChecked() is True
        assert win.install_update_btn.isVisible() is True
    finally:
        win.close()

    # Re-opening MainWindow reads persisted auto_check_updates=False
    win2 = MainWindow(library_db_path=db_path, check_updates_on_startup=False)
    try:
        assert win2.auto_update_checkbox.isChecked() is False
    finally:
        win2.close()
