"""Offline local media library scanner, metadata prober, thumbnailer, and SQLite catalog."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .security import MAX_THUMBNAIL_BYTES, is_safe_image_bytes

VIDEO_EXTENSIONS: frozenset[str] = frozenset(
    {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".ts", ".wmv", ".flv", ".mpg", ".mpeg"}
)
IMAGE_EXTENSIONS: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp")
FOLDER_POSTER_NAMES: tuple[str, ...] = ("poster", "folder", "cover")
WATCHED_THRESHOLD_RATIO = 0.90
RESUME_MIN_POSITION_MS = 3_000

_EPISODE_RE = re.compile(
    r"(?:^|[\s._\-\[\(])(?:S(?P<season>\d{1,2})[\s._\-]*E(?P<episode>\d{1,3})|(?P<alt_season>\d{1,2})x(?P<alt_episode>\d{1,3}))(?=$|[\s._\-\]\)])",
    re.IGNORECASE,
)
_SEASON_DIR_RE = re.compile(r"^(?:season|series|staffel|s)[\s._\-]*\d{1,2}$", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_BRACKETED_TAG_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)")
_RELEASE_TOKEN_RE = re.compile(
    r"\b(?:2160p|1080p|720p|480p|360p|4k|uhd|hdr|hdr10|dv|bluray|blu-ray|bdrip|brrip|"
    r"web-?dl|webrip|hdrip|dvdrip|hdtv|remux|proper|repack|extended|unrated|directors\.?cut|"
    r"x264|x265|h\.?264|h\.?265|hevc|av1|xvid|divx|aac|ac3|eac3|dts|ddp?\d(?:\.\d)?|"
    r"10bit|8bit|multi|dual)\b",
    re.IGNORECASE,
)
_SEP_RE = re.compile(r"[._]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_SKIP_DIR_NAMES: frozenset[str] = frozenset({"$recycle.bin", "system volume information"})


def get_default_library_dir() -> Path:
    """Return the platform-appropriate local data directory for the media library."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "video-src-extractor"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "video-src-extractor"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".local" / "share")
    return base / "video-src-extractor"


@dataclass
class ParsedFilename:
    """Structured title, year, and episode metadata inferred from a filename and path."""

    title: str
    year: int | None = None
    media_type: str = "movie"
    show_name: str | None = None
    season_number: int | None = None
    episode_number: int | None = None


@dataclass
class VideoProbeResult:
    """Technical stream and container metadata extracted from ffprobe."""

    duration_ms: int = 0
    width: int = 0
    height: int = 0
    resolution_label: str = "Unknown"
    video_codec: str = ""
    audio_codec: str = ""
    embedded_title: str | None = None
    embedded_year: int | None = None


@dataclass
class LibraryItem:
    """Cataloged local video item persisted in the media library database."""

    file_path: str
    folder_root: str
    title: str
    year: int | None = None
    media_type: str = "movie"
    show_name: str | None = None
    season_number: int | None = None
    episode_number: int | None = None
    subfolder: str = ""
    duration_ms: int = 0
    width: int = 0
    height: int = 0
    resolution_label: str = "Unknown"
    video_codec: str = ""
    audio_codec: str = ""
    container_format: str = ""
    file_size_bytes: int = 0
    file_mtime: float = 0.0
    added_at: float = 0.0
    last_played_at: float | None = None
    position_ms: int = 0
    watched: bool = False
    thumbnail_path: str | None = None

    @property
    def progress_ratio(self) -> float:
        """Return playback completion ratio in [0.0, 1.0]."""
        if self.duration_ms <= 0 or self.position_ms <= 0:
            return 0.0
        return max(0.0, min(1.0, self.position_ms / self.duration_ms))

    @property
    def is_in_progress(self) -> bool:
        """Return True when the video has meaningful resume progress and is not watched."""
        if self.watched or self.position_ms < RESUME_MIN_POSITION_MS:
            return False
        if self.duration_ms > 0 and self.progress_ratio >= WATCHED_THRESHOLD_RATIO:
            return False
        return True

    @property
    def episode_code(self) -> str | None:
        """Return SxxEyy code when both season and episode numbers are present."""
        if self.season_number is None or self.episode_number is None:
            return None
        return f"S{self.season_number:02d}E{self.episode_number:02d}"

    @property
    def group_name(self) -> str | None:
        """Return the TV show name or top-level subfolder name for grouping."""
        if self.media_type == "episode" and self.show_name:
            return self.show_name
        if self.subfolder:
            parts = [p for p in Path(self.subfolder).parts if p not in (".", "")]
            if parts:
                return parts[0]
        return None


@dataclass
class ScanSummary:
    """Aggregate counters returned after scanning one or more library folders."""

    scanned: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0
    removed: int = 0
    errors: int = 0


def classify_resolution_label(width: int, height: int) -> str:
    """Classify pixel dimensions into standard quality labels (4K, 1080p, 720p, 480p)."""
    if height >= 2160 or width >= 3840:
        return "4K"
    if height >= 1080 or width >= 1920:
        return "1080p"
    if height >= 720 or width >= 1280:
        return "720p"
    if height >= 480:
        return "480p"
    if height > 0:
        return f"{height}p"
    return "Unknown"


def format_file_size(num_bytes: int) -> str:
    """Format byte count as a compact human-readable size string."""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return "0 B"


def _clean_title_fragment(raw: str) -> str:
    text = _SEP_RE.sub(" ", raw)
    text = _BRACKETED_TAG_RE.sub(" ", text)
    text = _RELEASE_TOKEN_RE.sub(" ", text)
    text = _MULTI_SPACE_RE.sub(" ", text).strip(" -–—.,_([")
    return text


def _infer_show_from_path(video_path: Path, folder_root: Path | None) -> str | None:
    parent = video_path.parent
    if folder_root is not None:
        try:
            rel_parts = parent.relative_to(folder_root).parts
        except ValueError:
            rel_parts = ()
        candidates = [p for p in rel_parts if p and not _SEASON_DIR_RE.match(p)]
        if candidates:
            cleaned = _clean_title_fragment(candidates[-1])
            return cleaned or candidates[-1]
        return None

    if _SEASON_DIR_RE.match(parent.name) and parent.parent != parent:
        cleaned = _clean_title_fragment(parent.parent.name)
        return cleaned or parent.parent.name
    return None


def parse_video_filename(path: Path, folder_root: Path | None = None) -> ParsedFilename:
    """Parse movie or TV episode title, year, and season/episode metadata from filename and path."""
    stem = path.stem

    ep_match = _EPISODE_RE.search(stem)
    if ep_match is not None:
        if ep_match.group("season") is not None:
            season_num = int(ep_match.group("season"))
            episode_num = int(ep_match.group("episode"))
        else:
            season_num = int(ep_match.group("alt_season"))
            episode_num = int(ep_match.group("alt_episode"))

        before = stem[: ep_match.start()]
        after = stem[ep_match.end() :]

        year_match = _YEAR_RE.search(before)
        year = int(year_match.group(1)) if year_match else None
        if year_match is not None:
            before = before[: year_match.start()].rstrip(" ([")

        show_name = _clean_title_fragment(before)
        if not show_name:
            show_name = _infer_show_from_path(path, folder_root) or "Unknown Show"

        ep_subtitle = _clean_title_fragment(after)
        code = f"S{season_num:02d}E{episode_num:02d}"
        title = f"{show_name} {code} - {ep_subtitle}" if ep_subtitle else f"{show_name} {code}"

        return ParsedFilename(
            title=title,
            year=year,
            media_type="episode",
            show_name=show_name,
            season_number=season_num,
            episode_number=episode_num,
        )

    # Movie / standalone video parsing
    working = _SEP_RE.sub(" ", stem)
    year: int | None = None
    year_matches = list(_YEAR_RE.finditer(working))
    if year_matches:
        # Prefer the last plausible release year if preceded by title text
        for m in reversed(year_matches):
            if m.start() > 0:
                year = int(m.group(1))
                working = working[: m.start()].rstrip(" ([")
                break

    cleaned_title = _clean_title_fragment(working)
    if not cleaned_title:
        cleaned_title = stem.replace("_", " ").replace(".", " ").strip() or path.name

    return ParsedFilename(
        title=cleaned_title,
        year=year,
        media_type="movie",
    )


def probe_video_metadata(path: Path) -> VideoProbeResult:
    """Inspect a local video file using ffprobe and return duration, resolution, codecs, and tags."""
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin is None or not path.is_file():
        return VideoProbeResult()

    cmd = [
        ffprobe_bin,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=15,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return VideoProbeResult()
        payload = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError):
        return VideoProbeResult()

    fmt_info = payload.get("format") or {}
    streams = payload.get("streams") or []

    duration_ms = 0
    raw_duration = fmt_info.get("duration")
    if raw_duration is not None:
        try:
            duration_ms = max(0, int(round(float(raw_duration) * 1000)))
        except (TypeError, ValueError):
            duration_ms = 0

    width = 0
    height = 0
    video_codec = ""
    audio_codec = ""

    for stream in streams:
        codec_type = str(stream.get("codec_type") or "").lower()
        disposition = stream.get("disposition") or {}
        if codec_type == "video" and not video_codec:
            if disposition.get("attached_pic") == 1:
                continue
            video_codec = str(stream.get("codec_name") or "").lower()
            try:
                width = max(0, int(stream.get("width") or 0))
                height = max(0, int(stream.get("height") or 0))
            except (TypeError, ValueError):
                width, height = 0, 0
            if duration_ms == 0 and stream.get("duration") is not None:
                try:
                    duration_ms = max(0, int(round(float(stream["duration"]) * 1000)))
                except (TypeError, ValueError):
                    pass
        elif codec_type == "audio" and not audio_codec:
            audio_codec = str(stream.get("codec_name") or "").lower()

    tags = fmt_info.get("tags") or {}
    lower_tags = {str(k).lower(): str(v).strip() for k, v in tags.items() if v is not None}
    embedded_title = lower_tags.get("title") or None
    if embedded_title:
        # Ignore generic/filename-like or overly noisy embedded titles unless clean
        embedded_title = _MULTI_SPACE_RE.sub(" ", embedded_title).strip() or None

    embedded_year: int | None = None
    raw_date = lower_tags.get("date") or lower_tags.get("year") or ""
    ym = _YEAR_RE.search(raw_date)
    if ym:
        embedded_year = int(ym.group(1))

    return VideoProbeResult(
        duration_ms=duration_ms,
        width=width,
        height=height,
        resolution_label=classify_resolution_label(width, height),
        video_codec=video_codec,
        audio_codec=audio_codec,
        embedded_title=embedded_title,
        embedded_year=embedded_year,
    )


def _is_valid_image_file(candidate: Path) -> bool:
    try:
        if not candidate.is_file():
            return False
        size = candidate.stat().st_size
        if size <= 0 or size > MAX_THUMBNAIL_BYTES:
            return False
        with candidate.open("rb") as fh:
            header = fh.read(32)
        return is_safe_image_bytes(header)
    except OSError:
        return False


def find_sidecar_poster(video_path: Path, *, allow_folder_poster: bool = False) -> Path | None:
    """Locate a valid sidecar poster image adjacent to a video file."""
    parent = video_path.parent
    stem = video_path.stem
    candidates: list[Path] = []
    for ext in IMAGE_EXTENSIONS:
        candidates.append(parent / f"{stem}{ext}")
        candidates.append(parent / f"{stem}-poster{ext}")
    if allow_folder_poster:
        for name in FOLDER_POSTER_NAMES:
            for ext in IMAGE_EXTENSIONS:
                candidates.append(parent / f"{name}{ext}")

    for cand in candidates:
        if _is_valid_image_file(cand):
            return cand
    return None


def generate_video_thumbnail(
    video_path: Path,
    cache_dir: Path,
    *,
    duration_ms: int = 0,
    file_size: int = 0,
    file_mtime: float = 0.0,
) -> Path | None:
    """Extract and cache a JPEG thumbnail frame from video_path using ffmpeg."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{video_path}|{file_size}|{file_mtime}".encode("utf-8")).hexdigest()[:20]
    out_path = cache_dir / f"{digest}.jpg"
    if _is_valid_image_file(out_path):
        return out_path

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None or not video_path.is_file():
        return None

    seek_seconds = min(max((duration_ms / 1000.0) * 0.15, 2.0), 60.0) if duration_ms > 3_000 else 0.0
    seek_attempts = [seek_seconds, 0.0] if seek_seconds > 0.0 else [0.0]

    for seek_s in seek_attempts:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-ss",
            f"{seek_s:.2f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            "scale=480:-2",
            "-q:v",
            "4",
            str(out_path),
        ]
        try:
            subprocess.run(
                cmd,
                capture_output=True,
                timeout=15,
                stdin=subprocess.DEVNULL,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if _is_valid_image_file(out_path):
            return out_path

    if out_path.exists():
        try:
            out_path.unlink()
        except OSError:
            pass
    return None


class MediaLibraryStore:
    """SQLite-backed local media library catalog and progress store."""

    def __init__(
        self,
        db_path: Path | None = None,
        thumbnail_cache_dir: Path | None = None,
    ) -> None:
        resolved_db = Path(db_path) if db_path is not None else (get_default_library_dir() / "library.sqlite3")
        resolved_db.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = resolved_db
        self.thumbnail_cache_dir = (
            Path(thumbnail_cache_dir)
            if thumbnail_cache_dir is not None
            else (resolved_db.parent / "thumbnails")
        )
        self.thumbnail_cache_dir.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA busy_timeout=5000;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS library_folders (
                folder_path TEXT PRIMARY KEY,
                added_at REAL NOT NULL,
                last_scanned_at REAL
            );

            CREATE TABLE IF NOT EXISTS media_items (
                file_path TEXT PRIMARY KEY,
                folder_root TEXT NOT NULL,
                title TEXT NOT NULL,
                year INTEGER,
                media_type TEXT NOT NULL DEFAULT 'movie',
                show_name TEXT,
                season_number INTEGER,
                episode_number INTEGER,
                subfolder TEXT NOT NULL DEFAULT '',
                duration_ms INTEGER NOT NULL DEFAULT 0,
                width INTEGER NOT NULL DEFAULT 0,
                height INTEGER NOT NULL DEFAULT 0,
                resolution_label TEXT NOT NULL DEFAULT 'Unknown',
                video_codec TEXT NOT NULL DEFAULT '',
                audio_codec TEXT NOT NULL DEFAULT '',
                container_format TEXT NOT NULL DEFAULT '',
                file_size_bytes INTEGER NOT NULL DEFAULT 0,
                file_mtime REAL NOT NULL DEFAULT 0.0,
                added_at REAL NOT NULL,
                last_played_at REAL,
                position_ms INTEGER NOT NULL DEFAULT 0,
                watched INTEGER NOT NULL DEFAULT 0,
                thumbnail_path TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_media_items_folder_root ON media_items(folder_root);
            CREATE INDEX IF NOT EXISTS idx_media_items_show_name ON media_items(show_name);
            CREATE INDEX IF NOT EXISTS idx_media_items_watched ON media_items(watched);
            CREATE INDEX IF NOT EXISTS idx_media_items_last_played ON media_items(last_played_at);
            """
        )
        self._conn.commit()

    @staticmethod
    def _normalize_path(path: str | Path) -> str:
        return str(Path(path).expanduser().resolve())

    @staticmethod
    def _row_to_item(row: sqlite3.Row) -> LibraryItem:
        return LibraryItem(
            file_path=row["file_path"],
            folder_root=row["folder_root"],
            title=row["title"],
            year=row["year"],
            media_type=row["media_type"],
            show_name=row["show_name"],
            season_number=row["season_number"],
            episode_number=row["episode_number"],
            subfolder=row["subfolder"],
            duration_ms=int(row["duration_ms"] or 0),
            width=int(row["width"] or 0),
            height=int(row["height"] or 0),
            resolution_label=row["resolution_label"] or "Unknown",
            video_codec=row["video_codec"] or "",
            audio_codec=row["audio_codec"] or "",
            container_format=row["container_format"] or "",
            file_size_bytes=int(row["file_size_bytes"] or 0),
            file_mtime=float(row["file_mtime"] or 0.0),
            added_at=float(row["added_at"] or 0.0),
            last_played_at=float(row["last_played_at"]) if row["last_played_at"] is not None else None,
            position_ms=int(row["position_ms"] or 0),
            watched=bool(row["watched"]),
            thumbnail_path=row["thumbnail_path"],
        )

    def add_folder(self, folder_path: str | Path) -> str:
        """Register a folder path in the persistent library folder list."""
        norm = self._normalize_path(folder_path)
        self._conn.execute(
            "INSERT OR IGNORE INTO library_folders (folder_path, added_at) VALUES (?, ?)",
            (norm, time.time()),
        )
        self._conn.commit()
        return norm

    def remove_folder(self, folder_path: str | Path) -> None:
        """Unregister a folder path and remove its cataloged media items."""
        norm = self._normalize_path(folder_path)
        self._conn.execute("DELETE FROM media_items WHERE folder_root = ?", (norm,))
        self._conn.execute("DELETE FROM library_folders WHERE folder_path = ?", (norm,))
        self._conn.commit()

    def list_folders(self) -> list[str]:
        """Return all registered library folder paths in order of addition."""
        rows = self._conn.execute(
            "SELECT folder_path FROM library_folders ORDER BY added_at ASC, folder_path ASC"
        ).fetchall()
        return [str(r["folder_path"]) for r in rows]

    def scan_folder(
        self,
        folder_path: str | Path,
        *,
        progress_cb: Callable[[int, int, str], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ScanSummary:
        """Recursively scan folder_path, updating metadata and thumbnails incrementally."""
        root_str = self.add_folder(folder_path)
        root_path = Path(root_str)
        summary = ScanSummary()

        if not root_path.is_dir():
            return summary

        discovered_videos: list[Path] = []
        videos_per_dir: dict[Path, int] = {}

        for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
            if cancel_check is not None and cancel_check():
                return summary
            dirnames[:] = sorted(
                d
                for d in dirnames
                if not d.startswith(".") and d.lower() not in _SKIP_DIR_NAMES
            )
            cur_dir = Path(dirpath)
            for fname in sorted(filenames):
                if fname.startswith("."):
                    continue
                p = cur_dir / fname
                if p.suffix.lower() in VIDEO_EXTENSIONS:
                    discovered_videos.append(p)
                    videos_per_dir[cur_dir] = videos_per_dir.get(cur_dir, 0) + 1

        existing_rows = {
            str(r["file_path"]): r
            for r in self._conn.execute(
                "SELECT * FROM media_items WHERE folder_root = ?", (root_str,)
            ).fetchall()
        }

        total = len(discovered_videos)
        seen_paths: set[str] = set()
        cancelled = False

        for idx, video_path in enumerate(discovered_videos):
            if cancel_check is not None and cancel_check():
                cancelled = True
                break

            file_str = str(video_path.resolve())
            seen_paths.add(file_str)
            summary.scanned += 1
            if progress_cb is not None:
                progress_cb(idx + 1, total, video_path.name)

            try:
                st = video_path.stat()
            except OSError:
                summary.errors += 1
                continue

            file_size = int(st.st_size)
            file_mtime = float(st.st_mtime)
            existing = existing_rows.get(file_str)

            if existing is not None:
                same_size = int(existing["file_size_bytes"]) == file_size
                same_mtime = abs(float(existing["file_mtime"]) - file_mtime) < 1e-3
                existing_thumb = existing["thumbnail_path"]
                thumb_ok = bool(existing_thumb and _is_valid_image_file(Path(existing_thumb)))
                if same_size and same_mtime and thumb_ok:
                    summary.skipped += 1
                    continue

            parsed = parse_video_filename(video_path, folder_root=root_path)
            probe = probe_video_metadata(video_path)

            title = parsed.title
            if (
                parsed.media_type == "movie"
                and probe.embedded_title
                and Path(probe.embedded_title).suffix.lower() not in VIDEO_EXTENSIONS
                and len(probe.embedded_title) <= 120
                and len(parsed.title) <= 4
            ):
                title = probe.embedded_title

            year = parsed.year or probe.embedded_year

            try:
                rel_parent = video_path.parent.relative_to(root_path)
                subfolder = "" if str(rel_parent) == "." else rel_parent.as_posix()
            except ValueError:
                subfolder = ""

            allow_folder_poster = videos_per_dir.get(video_path.parent, 0) == 1
            poster_path = find_sidecar_poster(video_path, allow_folder_poster=allow_folder_poster)
            if poster_path is None:
                poster_path = generate_video_thumbnail(
                    video_path,
                    self.thumbnail_cache_dir,
                    duration_ms=probe.duration_ms,
                    file_size=file_size,
                    file_mtime=file_mtime,
                )

            container = video_path.suffix.lstrip(".").upper() or "VIDEO"
            now = time.time()

            if existing is None:
                self._conn.execute(
                    """
                    INSERT INTO media_items (
                        file_path, folder_root, title, year, media_type, show_name,
                        season_number, episode_number, subfolder, duration_ms,
                        width, height, resolution_label, video_codec, audio_codec,
                        container_format, file_size_bytes, file_mtime, added_at,
                        last_played_at, position_ms, watched, thumbnail_path
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, 0, ?)
                    """,
                    (
                        file_str,
                        root_str,
                        title,
                        year,
                        parsed.media_type,
                        parsed.show_name,
                        parsed.season_number,
                        parsed.episode_number,
                        subfolder,
                        probe.duration_ms,
                        probe.width,
                        probe.height,
                        probe.resolution_label,
                        probe.video_codec,
                        probe.audio_codec,
                        container,
                        file_size,
                        file_mtime,
                        now,
                        str(poster_path) if poster_path else None,
                    ),
                )
                summary.added += 1
            else:
                self._conn.execute(
                    """
                    UPDATE media_items SET
                        title = ?, year = ?, media_type = ?, show_name = ?,
                        season_number = ?, episode_number = ?, subfolder = ?,
                        duration_ms = ?, width = ?, height = ?, resolution_label = ?,
                        video_codec = ?, audio_codec = ?, container_format = ?,
                        file_size_bytes = ?, file_mtime = ?, thumbnail_path = ?
                    WHERE file_path = ?
                    """,
                    (
                        title,
                        year,
                        parsed.media_type,
                        parsed.show_name,
                        parsed.season_number,
                        parsed.episode_number,
                        subfolder,
                        probe.duration_ms,
                        probe.width,
                        probe.height,
                        probe.resolution_label,
                        probe.video_codec,
                        probe.audio_codec,
                        container,
                        file_size,
                        file_mtime,
                        str(poster_path) if poster_path else None,
                        file_str,
                    ),
                )
                summary.updated += 1

        if not cancelled:
            missing_paths = [p for p in existing_rows if p not in seen_paths]
            if missing_paths:
                self._conn.executemany(
                    "DELETE FROM media_items WHERE file_path = ?",
                    [(p,) for p in missing_paths],
                )
                summary.removed += len(missing_paths)

            self._conn.execute(
                "UPDATE library_folders SET last_scanned_at = ? WHERE folder_path = ?",
                (time.time(), root_str),
            )

        self._conn.commit()
        return summary

    def scan_all_folders(
        self,
        *,
        progress_cb: Callable[[int, int, str], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ScanSummary:
        """Scan every registered folder and aggregate the scan results."""
        aggregate = ScanSummary()
        for folder in self.list_folders():
            if cancel_check is not None and cancel_check():
                break
            part = self.scan_folder(folder, progress_cb=progress_cb, cancel_check=cancel_check)
            aggregate.scanned += part.scanned
            aggregate.added += part.added
            aggregate.updated += part.updated
            aggregate.skipped += part.skipped
            aggregate.removed += part.removed
            aggregate.errors += part.errors
        return aggregate

    def list_items(
        self,
        *,
        search: str = "",
        watched_filter: str = "all",
        resolution_filter: str = "all",
        folder_filter: str = "all",
        sort_by: str = "title",
    ) -> list[LibraryItem]:
        """Query library items with search, status/quality/folder filters, and sorting."""
        clauses: list[str] = []
        params: list[object] = []

        if folder_filter and folder_filter != "all":
            clauses.append("folder_root = ?")
            params.append(self._normalize_path(folder_filter))

        wf = watched_filter.lower()
        if wf == "watched":
            clauses.append("watched = 1")
        elif wf == "unwatched":
            clauses.append("watched = 0")
        elif wf == "in_progress":
            clauses.append(
                "watched = 0 AND position_ms >= ? AND (duration_ms = 0 OR (CAST(position_ms AS REAL) / duration_ms) < ?)"
            )
            params.extend([RESUME_MIN_POSITION_MS, WATCHED_THRESHOLD_RATIO])

        rf = resolution_filter
        if rf in ("4K", "1080p", "720p"):
            clauses.append("resolution_label = ?")
            params.append(rf)
        elif rf == "SD":
            clauses.append("(resolution_label = '480p' OR (height > 0 AND height < 720))")

        search_clean = search.strip().lower()
        if search_clean:
            like_pat = f"%{search_clean}%"
            clauses.append(
                "(LOWER(title) LIKE ? OR LOWER(COALESCE(show_name, '')) LIKE ? OR "
                "LOWER(subfolder) LIKE ? OR LOWER(video_codec) LIKE ? OR LOWER(file_path) LIKE ?)"
            )
            params.extend([like_pat, like_pat, like_pat, like_pat, like_pat])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        order_map = {
            "title": "LOWER(title) ASC, season_number ASC, episode_number ASC",
            "date_added": "added_at DESC, LOWER(title) ASC",
            "recently_watched": "COALESCE(last_played_at, 0) DESC, added_at DESC, LOWER(title) ASC",
            "duration": "duration_ms DESC, LOWER(title) ASC",
            "resolution": "height DESC, width DESC, LOWER(title) ASC",
            "file_size": "file_size_bytes DESC, LOWER(title) ASC",
        }
        order_sql = order_map.get(sort_by, order_map["title"])

        rows = self._conn.execute(
            f"SELECT * FROM media_items {where_sql} ORDER BY {order_sql}",
            params,
        ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def get_item(self, file_path: str | Path) -> LibraryItem | None:
        """Return a single LibraryItem by file path, or None if not cataloged."""
        norm = self._normalize_path(file_path)
        row = self._conn.execute("SELECT * FROM media_items WHERE file_path = ?", (norm,)).fetchone()
        return self._row_to_item(row) if row is not None else None

    def update_playback_progress(
        self,
        file_path: str | Path,
        position_ms: int,
        duration_ms: int | None = None,
    ) -> LibraryItem | None:
        """Update playback resume position and automatically mark watched past 90%."""
        item = self.get_item(file_path)
        if item is None:
            return None

        pos = max(0, int(position_ms))
        effective_dur = item.duration_ms
        if duration_ms is not None and int(duration_ms) > 0:
            effective_dur = int(duration_ms)

        watched = item.watched
        if effective_dur > 0 and (pos / effective_dur) >= WATCHED_THRESHOLD_RATIO:
            watched = True

        now = time.time()
        self._conn.execute(
            """
            UPDATE media_items
            SET position_ms = ?, duration_ms = ?, watched = ?, last_played_at = ?
            WHERE file_path = ?
            """,
            (pos, effective_dur, 1 if watched else 0, now, item.file_path),
        )
        self._conn.commit()
        return self.get_item(item.file_path)

    def set_watched(self, file_path: str | Path, watched: bool) -> LibraryItem | None:
        """Explicitly mark a cataloged video as watched or unwatched and reset resume offset."""
        item = self.get_item(file_path)
        if item is None:
            return None

        watched_bool = bool(watched)
        if watched_bool:
            self._conn.execute(
                "UPDATE media_items SET watched = 1, position_ms = 0, last_played_at = ? WHERE file_path = ?",
                (time.time(), item.file_path),
            )
        else:
            self._conn.execute(
                "UPDATE media_items SET watched = 0, position_ms = 0 WHERE file_path = ?",
                (item.file_path,),
            )
        self._conn.commit()
        return self.get_item(item.file_path)

    def close(self) -> None:
        """Close the SQLite connection."""
        try:
            self._conn.close()
        except sqlite3.Error:
            pass
