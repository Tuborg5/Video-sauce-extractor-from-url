"""GitHub Releases self-updater with SHA-256 verification and safe Windows swap-and-relaunch."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Callable
from urllib.parse import urljoin, urlparse

import httpx

from ._version import GITHUB_REPO, __version__
from .security import MAX_REDIRECTS, has_control_chars

WINDOWS_ASSET_NAME = "VideoSourceExtractor-windows.zip"
WINDOWS_CHECKSUM_ASSET_NAME = "VideoSourceExtractor-windows.zip.sha256"
MAX_RELEASE_JSON_BYTES = 2 * 1024 * 1024
MAX_CHECKSUM_BYTES = 16 * 1024
MAX_UPDATE_ZIP_BYTES = 1024 * 1024 * 1024

_ALLOWED_GITHUB_HOSTS: frozenset[str] = frozenset({"api.github.com", "github.com"})
_SHA256_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")
_VERSION_RE = re.compile(r"^[vV]?(\d+(?:\.\d+)*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
_REDIRECT_STATUSES: frozenset[int] = frozenset({301, 302, 303, 307, 308})


class UpdateError(RuntimeError):
    """Raised when checking, downloading, verifying, or staging an update fails."""


@dataclass
class UpdateInfo:
    """Metadata describing the latest GitHub Release relative to the running version."""

    current_version: str
    latest_version: str
    tag_name: str
    release_url: str
    release_notes: str
    download_url: str | None
    checksum_url: str | None
    asset_size_bytes: int
    is_update_available: bool


def parse_version(version_str: str) -> tuple[tuple[int, ...], bool, str]:
    """Parse a semantic/tag version string into (numeric_parts, is_prerelease, prerelease_tag)."""
    cleaned = (version_str or "").strip()
    m = _VERSION_RE.match(cleaned)
    if m is None:
        raise ValueError(f"Invalid version string: {version_str!r}")
    numeric = tuple(int(part) for part in m.group(1).split("."))
    pre = (m.group(2) or "").strip()
    return numeric, bool(pre), pre.lower()


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if latest represents a strictly newer release than current."""
    try:
        lat_nums, lat_pre, lat_pre_tag = parse_version(latest)
        cur_nums, cur_pre, cur_pre_tag = parse_version(current)
    except ValueError:
        return False

    max_len = max(len(lat_nums), len(cur_nums))
    lat_padded = lat_nums + (0,) * (max_len - len(lat_nums))
    cur_padded = cur_nums + (0,) * (max_len - len(cur_nums))

    if lat_padded != cur_padded:
        return lat_padded > cur_padded
    if lat_pre != cur_pre:
        # Final release (is_pre=False) is newer than a pre-release of the same core version
        return not lat_pre
    if lat_pre and cur_pre:
        return lat_pre_tag > cur_pre_tag
    return False


def _validate_github_https_url(url: str) -> str:
    """Ensure a URL is a clean https:// URL targeting GitHub or GitHub asset CDNs."""
    if not url or not isinstance(url, str):
        raise UpdateError("Empty update URL")
    cleaned = url.strip()
    if not cleaned or has_control_chars(cleaned):
        raise UpdateError(f"Invalid update URL: {url!r}")
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme.lower() != "https" or not host:
        raise UpdateError(f"Update URL must use HTTPS: {url!r}")
    if host in _ALLOWED_GITHUB_HOSTS or host.endswith(".githubusercontent.com"):
        return cleaned
    raise UpdateError(f"Untrusted update host: {host!r}")


def _parse_sha256_response(text: str) -> str:
    return parse_sha256_text(text)


def parse_sha256_text(text: str) -> str:
    """Extract and normalize a 64-character hexadecimal SHA-256 digest from checksum text."""
    m = _SHA256_RE.search(text or "")
    if m is None:
        raise UpdateError("Checksum file does not contain a valid SHA-256 digest")
    return m.group(1).lower()


def _open_github_stream(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
):
    """Open a streaming GET request following only validated GitHub HTTPS redirects."""
    current_url = _validate_github_https_url(url)
    for _ in range(MAX_REDIRECTS + 1):
        req_cm = client.stream("GET", current_url, headers=headers, follow_redirects=False)
        resp = req_cm.__enter__()
        if resp.status_code in _REDIRECT_STATUSES:
            location = resp.headers.get("Location")
            req_cm.__exit__(None, None, None)
            if not location:
                raise UpdateError(f"Redirect response missing Location header ({resp.status_code})")
            current_url = _validate_github_https_url(urljoin(current_url, location))
            continue
        return req_cm, resp
    raise UpdateError("Too many redirects while fetching GitHub release data")


def _fetch_bounded_bytes(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    max_bytes: int,
) -> bytes:
    req_cm, resp = _open_github_stream(client, url, headers)
    try:
        if resp.status_code >= 400:
            raise UpdateError(f"GitHub returned HTTP {resp.status_code}")
        buf = bytearray()
        for chunk in resp.iter_bytes(65536):
            if not chunk:
                continue
            if len(buf) + len(chunk) > max_bytes:
                raise UpdateError("GitHub response exceeded maximum allowed size")
            buf.extend(chunk)
        return bytes(buf)
    finally:
        req_cm.__exit__(None, None, None)


def check_for_updates(
    current_version: str = __version__,
    repo: str = GITHUB_REPO,
    *,
    timeout_seconds: float = 10.0,
    client: httpx.Client | None = None,
) -> UpdateInfo:
    """Query the GitHub Releases API for the latest release and return UpdateInfo."""
    api_url = _validate_github_https_url(f"https://api.github.com/repos/{repo}/releases/latest")
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"video-src-extractor/{current_version}",
    }

    owns_client = client is None
    active_client = client or httpx.Client(
        timeout=httpx.Timeout(connect=timeout_seconds, read=timeout_seconds, write=10.0, pool=10.0)
    )
    try:
        raw = _fetch_bounded_bytes(active_client, api_url, headers, MAX_RELEASE_JSON_BYTES)
    except httpx.HTTPError as exc:
        raise UpdateError(f"Network error checking for updates: {exc}") from exc
    finally:
        if owns_client:
            active_client.close()

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError(f"Invalid release JSON from GitHub: {exc}") from exc

    tag_name = str(payload.get("tag_name") or "").strip()
    if not tag_name:
        raise UpdateError("GitHub release payload missing tag_name")

    latest_version = tag_name.lstrip("vV")
    default_rel_url = f"https://github.com/{repo}/releases/tag/{tag_name}"
    raw_rel_url = str(payload.get("html_url") or default_rel_url)
    try:
        release_url = _validate_github_https_url(raw_rel_url)
    except UpdateError:
        release_url = _validate_github_https_url(default_rel_url)

    download_url: str | None = None
    checksum_url: str | None = None
    asset_size_bytes = 0

    for asset in payload.get("assets") or []:
        name = str(asset.get("name") or "")
        raw_asset_url = str(asset.get("browser_download_url") or "")
        if name == WINDOWS_ASSET_NAME and raw_asset_url:
            download_url = _validate_github_https_url(raw_asset_url)
            try:
                asset_size_bytes = max(0, int(asset.get("size") or 0))
            except (TypeError, ValueError):
                asset_size_bytes = 0
        elif name == WINDOWS_CHECKSUM_ASSET_NAME and raw_asset_url:
            checksum_url = _validate_github_https_url(raw_asset_url)

    return UpdateInfo(
        current_version=current_version,
        latest_version=latest_version,
        tag_name=tag_name,
        release_url=release_url,
        release_notes=str(payload.get("body") or ""),
        download_url=download_url,
        checksum_url=checksum_url,
        asset_size_bytes=asset_size_bytes,
        is_update_available=is_newer_version(latest_version, current_version),
    )


def _validate_zip_member_name(name: str) -> PurePosixPath:
    if not name or has_control_chars(name):
        raise UpdateError(f"Unsafe zip member name: {name!r}")
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or PureWindowsPath(name).drive:
        raise UpdateError(f"Absolute path not allowed in update archive: {name!r}")
    posix = PurePosixPath(normalized)
    if ".." in posix.parts:
        raise UpdateError(f"Path traversal not allowed in update archive: {name!r}")
    return posix


def validate_update_zip(
    zip_path: Path,
    *,
    expected_exe_name: str = "VideoSourceExtractor.exe",
) -> None:
    """Validate zip integrity, block Zip Slip/symlinks, and confirm expected_exe_name exists."""
    if not zip_path.is_file():
        raise UpdateError(f"Update archive not found: {zip_path}")

    found_exe = False
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                raise UpdateError(f"Corrupt zip entry detected: {bad_member}")

            for info in zf.infolist():
                posix = _validate_zip_member_name(info.filename)
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise UpdateError(f"Symlink entries are not allowed in update archive: {info.filename!r}")
                if not info.is_dir():
                    if posix.parts == (expected_exe_name,) or (
                        len(posix.parts) == 2 and posix.parts[1] == expected_exe_name
                    ):
                        found_exe = True
    except zipfile.BadZipFile as exc:
        raise UpdateError(f"Downloaded file is not a valid zip archive: {exc}") from exc

    if not found_exe:
        raise UpdateError(f"Update archive does not contain {expected_exe_name}")


def download_and_verify_update(
    info: UpdateInfo,
    dest_dir: Path | None = None,
    *,
    progress_cb: Callable[[int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    client: httpx.Client | None = None,
) -> Path:
    """Download the Windows update zip and its .sha256 file, verifying digest and archive safety."""
    if not info.download_url:
        raise UpdateError(f"Release {info.tag_name} does not include {WINDOWS_ASSET_NAME}")
    if not info.checksum_url:
        raise UpdateError(
            f"Release {info.tag_name} is missing {WINDOWS_CHECKSUM_ASSET_NAME} for verification"
        )

    target_dir = Path(dest_dir) if dest_dir is not None else Path(tempfile.mkdtemp(prefix="vse_update_"))
    target_dir.mkdir(parents=True, exist_ok=True)
    dest_zip = target_dir / WINDOWS_ASSET_NAME
    headers = {"User-Agent": f"video-src-extractor/{info.current_version}"}

    owns_client = client is None
    active_client = client or httpx.Client(
        timeout=httpx.Timeout(connect=15.0, read=60.0, write=15.0, pool=15.0)
    )
    try:
        checksum_bytes = _fetch_bounded_bytes(
            active_client, info.checksum_url, headers, MAX_CHECKSUM_BYTES
        )
        expected_sha256 = parse_sha256_text(checksum_bytes.decode("utf-8", errors="replace"))

        req_cm, resp = _open_github_stream(active_client, info.download_url, headers)
        try:
            if resp.status_code >= 400:
                raise UpdateError(f"Download failed with HTTP {resp.status_code}")

            try:
                content_len = int(resp.headers.get("Content-Length") or 0)
            except ValueError:
                content_len = 0
            total_bytes = content_len or info.asset_size_bytes
            if total_bytes > MAX_UPDATE_ZIP_BYTES:
                raise UpdateError("Update archive exceeds maximum allowed size")

            hasher = hashlib.sha256()
            downloaded = 0
            with dest_zip.open("wb") as fh:
                for chunk in resp.iter_bytes(65536):
                    if cancel_check is not None and cancel_check():
                        raise UpdateError("Update download cancelled")
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if downloaded > MAX_UPDATE_ZIP_BYTES:
                        raise UpdateError("Update archive exceeded maximum allowed size")
                    hasher.update(chunk)
                    fh.write(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total_bytes)
        finally:
            req_cm.__exit__(None, None, None)

        actual_sha256 = hasher.hexdigest().lower()
        if not hmac.compare_digest(actual_sha256, expected_sha256):
            raise UpdateError(
                f"SHA-256 verification failed (expected {expected_sha256[:12]}..., got {actual_sha256[:12]}...)"
            )

        validate_update_zip(dest_zip)
        return dest_zip
    except UpdateError:
        dest_zip.unlink(missing_ok=True)
        raise
    except httpx.HTTPError as exc:
        dest_zip.unlink(missing_ok=True)
        raise UpdateError(f"Network error downloading update: {exc}") from exc
    except OSError as exc:
        dest_zip.unlink(missing_ok=True)
        raise UpdateError(f"Filesystem error saving update: {exc}") from exc
    finally:
        if owns_client:
            active_client.close()


def is_windows_frozen_app() -> bool:
    """Return True when running as a PyInstaller-packaged Windows application."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def get_app_install_dir() -> Path:
    """Return the directory containing the running executable."""
    return Path(sys.executable).resolve().parent


def is_directory_writable(directory: Path) -> bool:
    """Return True if a file can be created and removed inside directory."""
    if not directory.is_dir():
        return False
    probe = directory / f".vse_write_probe_{secrets.token_hex(6)}"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
        return True
    except OSError:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def stage_update_zip(
    zip_path: Path,
    stage_dir: Path,
    *,
    expected_exe_name: str = "VideoSourceExtractor.exe",
) -> Path:
    """Validate and safely extract zip_path into stage_dir, returning the directory containing the exe."""
    validate_update_zip(zip_path, expected_exe_name=expected_exe_name)
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)

    stage_root = stage_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            posix = _validate_zip_member_name(info.filename)
            if not posix.parts:
                continue
            target = (stage_root / Path(*posix.parts)).resolve()
            if stage_root != target and stage_root not in target.parents:
                raise UpdateError(f"Unsafe extraction path: {info.filename!r}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)

    if (stage_root / expected_exe_name).is_file():
        return stage_root
    subdirs = [p for p in stage_root.iterdir() if p.is_dir()]
    if len(subdirs) == 1 and (subdirs[0] / expected_exe_name).is_file():
        return subdirs[0]
    raise UpdateError(f"Could not locate {expected_exe_name} inside staged archive")


def _ps_quote(path: Path | str) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def build_windows_updater_script(
    *,
    app_pid: int,
    stage_dir: Path,
    app_dir: Path,
    exe_name: str = "VideoSourceExtractor.exe",
    work_dir: Path,
) -> str:
    """Build a PowerShell script that waits for exit, mirrors files, relaunches, and cleans up."""
    return (
        "$ErrorActionPreference = 'Stop'\n"
        f"$appPid = {int(app_pid)}\n"
        f"$stageDir = {_ps_quote(stage_dir)}\n"
        f"$appDir = {_ps_quote(app_dir)}\n"
        f"$exeName = {_ps_quote(exe_name)}\n"
        f"$workDir = {_ps_quote(work_dir)}\n"
        "Wait-Process -Id $appPid -Timeout 30 -ErrorAction SilentlyContinue\n"
        "Start-Sleep -Milliseconds 500\n"
        "& robocopy $stageDir $appDir /MIR /R:5 /W:1 /NFL /NDL /NJH /NJS /NC /NS | Out-Null\n"
        "if ($LASTEXITCODE -ge 8) {\n"
        "    throw \"robocopy failed with exit code $LASTEXITCODE\"\n"
        "}\n"
        "$exePath = Join-Path $appDir $exeName\n"
        "Start-Process -FilePath $exePath -WorkingDirectory $appDir\n"
        "try {\n"
        "    Remove-Item -LiteralPath $workDir -Recurse -Force -ErrorAction SilentlyContinue\n"
        "} catch {}\n"
    )


def launch_windows_self_update(
    zip_path: Path,
    *,
    app_dir: Path | None = None,
    exe_name: str = "VideoSourceExtractor.exe",
    current_pid: int | None = None,
) -> Path:
    """Stage zip_path and spawn a detached PowerShell updater that replaces app_dir after exit."""
    target_dir = (app_dir or get_app_install_dir()).resolve()
    if not is_directory_writable(target_dir):
        raise UpdateError(
            f"Cannot update read-only installation folder ({target_dir}). "
            "Move the app to a user-writable folder or run as administrator."
        )

    work_dir = zip_path.parent.resolve()
    stage_root = work_dir / "staged"
    staged_payload_dir = stage_update_zip(zip_path, stage_root, expected_exe_name=exe_name)

    script_path = work_dir / "apply_update.ps1"
    script_text = build_windows_updater_script(
        app_pid=current_pid if current_pid is not None else os.getpid(),
        stage_dir=staged_payload_dir,
        app_dir=target_dir,
        exe_name=exe_name,
        work_dir=work_dir,
    )
    script_path.write_text(script_text, encoding="utf-8")

    creation_flags = 0
    if sys.platform == "win32":
        creation_flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )

    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script_path),
        ],
        cwd=str(work_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=creation_flags,
    )
    return script_path
