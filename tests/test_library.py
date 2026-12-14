"""Unit and integration tests for the offline local media library and GUI integration."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtMultimedia import QMediaPlayer
from PyQt6.QtWidgets import QApplication

from video_src_extractor.gui import MainWindow
from video_src_extractor.library import (
    MediaLibraryStore,
    find_sidecar_poster,
    format_file_size,
    generate_video_thumbnail,
    parse_video_filename,
    probe_video_metadata,
)
from video_src_extractor.library_widget import LibraryGroupCard, LibraryItemCard, MediaLibraryWidget
from video_src_extractor.security import is_safe_image_bytes


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _wait_until(app: QApplication, predicate, timeout_s: float = 6.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.03)
    app.processEvents()
    return bool(predicate())


def _make_sample_video(
    dest: Path,
    *,
    width: int = 1280,
    height: int = 720,
    duration_s: int = 4,
    color: str = "#15803D",
) -> None:
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None:
        pytest.skip("ffmpeg not available")
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={width}x{height}:d={duration_s}:r=10",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration_s}",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(dest),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def test_parse_video_filename_movies_and_episodes(tmp_path: Path):
    m1 = parse_video_filename(tmp_path / "Inception.2010.1080p.BluRay.x264.mkv")
    assert m1.media_type == "movie"
    assert m1.title == "Inception"
    assert m1.year == 2010

    m2 = parse_video_filename(tmp_path / "The Matrix (1999) [1080p].mp4")
    assert m2.media_type == "movie"
    assert m2.title == "The Matrix"
    assert m2.year == 1999

    e1 = parse_video_filename(tmp_path / "Breaking.Bad.S01E02.Cats.in.the.Bag.720p.WEB-DL.mkv")
    assert e1.media_type == "episode"
    assert e1.show_name == "Breaking Bad"
    assert e1.season_number == 1
    assert e1.episode_number == 2
    assert "S01E02" in e1.title
    assert "Cats in the Bag" in e1.title

    e2 = parse_video_filename(tmp_path / "Dark.1x05.Truths.mp4")
    assert e2.media_type == "episode"
    assert e2.show_name == "Dark"
    assert e2.season_number == 1
    assert e2.episode_number == 5

    # Show name inferred from folder path when filename starts directly with S01E01
    folder_root = tmp_path / "Shows"
    ep_path = folder_root / "Andor" / "Season 1" / "S01E01.mp4"
    e3 = parse_video_filename(ep_path, folder_root=folder_root)
    assert e3.media_type == "episode"
    assert e3.show_name == "Andor"
    assert e3.season_number == 1
    assert e3.episode_number == 1


def test_probe_metadata_and_thumbnails(tmp_path: Path, sample_png_bytes: bytes):
    v720 = tmp_path / "Movie.One.2022.720p.mp4"
    v1080 = tmp_path / "MovieTwo" / "Movie.Two.2023.mp4"
    _make_sample_video(v720, width=1280, height=720, duration_s=5)
    _make_sample_video(v1080, width=1920, height=1080, duration_s=3)

    p720 = probe_video_metadata(v720)
    assert 4_000 <= p720.duration_ms <= 6_000
    assert p720.width == 1280
    assert p720.height == 720
    assert p720.resolution_label == "720p"
    assert p720.video_codec != ""
    assert p720.audio_codec != ""

    p1080 = probe_video_metadata(v1080)
    assert p1080.resolution_label == "1080p"

    cache_dir = tmp_path / "thumb_cache"
    st = v720.stat()
    thumb = generate_video_thumbnail(
        v720,
        cache_dir,
        duration_ms=p720.duration_ms,
        file_size=st.st_size,
        file_mtime=st.st_mtime,
    )
    assert thumb is not None and thumb.is_file()
    assert is_safe_image_bytes(thumb.read_bytes())

    # Sidecar poster takes priority over folder poster and thumbnail generation
    poster_file = v1080.parent / "poster.png"
    poster_file.write_bytes(sample_png_bytes)
    assert find_sidecar_poster(v1080, allow_folder_poster=False) is None
    assert find_sidecar_poster(v1080, allow_folder_poster=True) == poster_file

    exact_sidecar = v1080.with_suffix(".png")
    exact_sidecar.write_bytes(sample_png_bytes)
    assert find_sidecar_poster(v1080, allow_folder_poster=True) == exact_sidecar
    assert format_file_size(1536) == "1.5 KB"


def test_store_persistence_incremental_scan_and_queries(tmp_path: Path):
    media_dir = tmp_path / "Movies"
    v1 = media_dir / "Alpha.Movie.2021.1080p.mp4"
    v2 = media_dir / "Beta.Movie.2020.480p.mp4"
    ep1 = media_dir / "ShowOne" / "Season 1" / "ShowOne.S01E01.Pilot.mp4"
    _make_sample_video(v1, width=1920, height=1080, duration_s=10)
    _make_sample_video(v2, width=640, height=480, duration_s=4)
    _make_sample_video(ep1, width=1280, height=720, duration_s=6)

    db_path = tmp_path / "db" / "library.sqlite3"
    store = MediaLibraryStore(db_path=db_path)
    try:
        summary1 = store.scan_folder(media_dir)
        assert summary1.scanned == 3
        assert summary1.added == 3
        assert summary1.skipped == 0

        # Update playback progress on Alpha (5s / ~10s -> in progress) and mark Beta watched
        alpha_updated = store.update_playback_progress(v1, 5_000)
        assert alpha_updated is not None
        assert alpha_updated.is_in_progress is True
        assert alpha_updated.watched is False

        beta_watched = store.set_watched(v2, True)
        assert beta_watched is not None
        assert beta_watched.watched is True

        # Incremental rescan skips unchanged files and preserves watched/progress
        summary2 = store.scan_folder(media_dir)
        assert summary2.scanned == 3
        assert summary2.added == 0
        assert summary2.skipped == 3

        alpha_after = store.get_item(v1)
        assert alpha_after is not None and alpha_after.position_ms == 5_000
        beta_after = store.get_item(v2)
        assert beta_after is not None and beta_after.watched is True
    finally:
        store.close()

    # Reopen store across restart, verify persistence, filters, and deletion pruning
    reopened = MediaLibraryStore(db_path=db_path)
    try:
        assert [Path(f) for f in reopened.list_folders()] == [media_dir.resolve()]
        assert len(reopened.list_items()) == 3
        assert [i.title for i in reopened.list_items(watched_filter="watched")] == ["Beta Movie"]
        assert [i.title for i in reopened.list_items(watched_filter="in_progress")] == ["Alpha Movie"]
        assert [i.title for i in reopened.list_items(resolution_filter="1080p")] == ["Alpha Movie"]
        assert [i.title for i in reopened.list_items(resolution_filter="720p")] == ["ShowOne S01E01 - Pilot"]
        assert [i.title for i in reopened.list_items(resolution_filter="SD")] == ["Beta Movie"]
        assert len(reopened.list_items(search="ShowOne")) == 1

        by_dur = reopened.list_items(sort_by="duration")
        assert by_dur[0].title == "Alpha Movie"
        by_res = reopened.list_items(sort_by="resolution")
        assert by_res[0].title == "Alpha Movie"

        # Delete v2 from disk and rescan
        v2.unlink()
        summary3 = reopened.scan_folder(media_dir)
        assert summary3.removed == 1
        assert len(reopened.list_items()) == 2
    finally:
        reopened.close()


def test_library_widget_grouping_filters_and_signals(qapp, tmp_path: Path):
    media_dir = tmp_path / "LibraryRoot"
    movie = media_dir / "Standalone.Film.2019.mp4"
    ep1 = media_dir / "SpaceShow" / "SpaceShow.S01E01.Launch.mp4"
    ep2 = media_dir / "SpaceShow" / "SpaceShow.S01E02.Orbit.mp4"
    _make_sample_video(movie, width=1280, height=720, duration_s=8)
    _make_sample_video(ep1, width=1280, height=720, duration_s=4)
    _make_sample_video(ep2, width=1280, height=720, duration_s=4)

    db_path = tmp_path / "ui_lib.sqlite3"
    widget = MediaLibraryWidget(db_path=db_path)
    widget.resize(900, 640)
    widget.show()
    try:
        widget.add_folder(media_dir, auto_scan=True)
        assert _wait_until(
            qapp,
            lambda: widget._scan_worker is None or not widget._scan_worker.isRunning(),
            timeout_s=10.0,
        )
        qapp.processEvents()

        # Grouped view shows SpaceShow group card and Standalone Film item card
        group_cards = widget.library_container.findChildren(LibraryGroupCard)
        item_cards = widget.library_container.findChildren(LibraryItemCard)
        assert len(group_cards) == 1
        assert group_cards[0].group_name == "SpaceShow"
        assert len(item_cards) == 1
        assert item_cards[0].item.title == "Standalone Film"

        # Drill into SpaceShow group
        group_cards[0].open_btn.click()
        qapp.processEvents()
        assert widget.group_bar.isVisible() is True
        ep_cards = widget.library_container.findChildren(LibraryItemCard)
        assert [c.item.episode_code for c in ep_cards] == ["S01E01", "S01E02"]

        # Back to root library
        widget.back_btn.click()
        qapp.processEvents()
        assert widget.group_bar.isVisible() is False

        # Flat view shows all 3 item cards
        widget.group_checkbox.setChecked(False)
        qapp.processEvents()
        all_cards = widget.library_container.findChildren(LibraryItemCard)
        assert len(all_cards) == 3

        # Mark Standalone Film as watched via card button
        film_card = next(c for c in all_cards if c.item.title == "Standalone Film")
        film_card.watched_btn.click()
        qapp.processEvents()
        assert widget.store.get_item(movie).watched is True

        # Filter to Watched
        idx_watched = widget.watched_combo.findData("watched")
        widget.watched_combo.setCurrentIndex(idx_watched)
        qapp.processEvents()
        watched_cards = widget.library_container.findChildren(LibraryItemCard)
        assert [c.item.title for c in watched_cards] == ["Standalone Film"]

        # Reset filter, simulate in-progress -> Continue Watching section appears & emits resume ms
        widget.watched_combo.setCurrentIndex(0)
        widget.record_playback_progress(str(ep1.resolve()), 3_500, 10_000)
        qapp.processEvents()
        cards_after_prog = widget.library_container.findChildren(LibraryItemCard)
        ep1_resume_cards = [c for c in cards_after_prog if c.item.file_path == str(ep1.resolve())]
        assert any("Resume" in c.play_btn.text() for c in ep1_resume_cards)

        emitted: list[tuple[str, int]] = []
        widget.play_requested.connect(lambda item, pos: emitted.append((item.file_path, pos)))
        ep1_resume_cards[0].play_btn.click()
        assert emitted == [(str(ep1.resolve()), 3_500)]
    finally:
        widget.cleanup()
        widget.close()


def test_mainwindow_library_tab_play_resume_and_autowatch(qapp, tmp_path: Path):
    media_dir = tmp_path / "MyMovies"
    movie = media_dir / "Feature.Film.2024.mp4"
    _make_sample_video(movie, width=1280, height=720, duration_s=12)

    db_path = tmp_path / "main_lib.sqlite3"
    win = MainWindow(library_db_path=db_path)
    win.show()
    try:
        # Start page is directly Media Library
        qapp.processEvents()
        assert win.main_stack.currentIndex() == MainWindow.PAGE_LIBRARY
        assert win.library_tab_btn.isChecked() is True

        win.media_library.add_folder(media_dir, auto_scan=True)
        assert _wait_until(
            qapp,
            lambda: win.media_library._scan_worker is None or not win.media_library._scan_worker.isRunning(),
            timeout_s=10.0,
        )
        qapp.processEvents()

        # Pre-seed a 5s resume position and refresh
        win.media_library.record_playback_progress(str(movie.resolve()), 5_000, 12_000)
        qapp.processEvents()

        cards = win.media_library.library_container.findChildren(LibraryItemCard)
        assert len(cards) >= 1
        cards[0].play_btn.click()
        qapp.processEvents()

        # Switched to full-width Media Player and loaded movie resuming near 5s
        assert win.main_stack.currentIndex() == MainWindow.PAGE_PLAYER
        assert win.now_playing_btn.isVisible() is True
        assert _wait_until(
            qapp,
            lambda: (
                win.media_player.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and win.media_player.current_position_ms() >= 4_500
            ),
            timeout_s=8.0,
        )

        # Back button pauses playback and returns to Media Library
        win.player_back_btn.click()
        qapp.processEvents()
        assert win.main_stack.currentIndex() == MainWindow.PAGE_LIBRARY
        assert win.library_tab_btn.isChecked() is True
        assert _wait_until(
            qapp,
            lambda: win.media_player.player.playbackState() == QMediaPlayer.PlaybackState.PausedState,
            timeout_s=4.0,
        )

        # Simulate EndOfMedia -> auto-marks movie as watched in library store
        win.media_player._on_media_status_changed(QMediaPlayer.MediaStatus.EndOfMedia)
        qapp.processEvents()
        item = win.media_library.store.get_item(movie)
        assert item is not None
        assert item.watched is True
    finally:
        win.close()
