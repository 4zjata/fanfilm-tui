"""Testy jednostkowe DownloadProgressTracker (wątek B WIP: ETA, wielopobieranie)."""
from tui.trackers import DownloadProgressTracker


def _dl(state='running', percent=50, downloaded=100 * 1024 * 1024, speed='2.0'):
    return {'state': state, 'percent': percent, 'downloaded': downloaded, 'speed': speed}


def test_eta_http_mbps():
    t = DownloadProgressTracker()
    # 100 MB z 200 MB przy 2 MB/s → 50 s
    eta = t.get_eta_for(_dl())
    assert eta == '00:50', eta


def test_eta_hls_multiplier():
    t = DownloadProgressTracker()
    # HLS: 60 s wideo pobrane (50%), speed 2x → zostało 30 s
    eta = t.get_eta_for(_dl(downloaded=60, speed='2x'))
    assert eta == '00:30', eta


def test_eta_over_hour_format():
    t = DownloadProgressTracker()
    # 100 MB z 10 GB przy 1 MB/s → ~2:44:48
    eta = t.get_eta_for(_dl(percent=1, downloaded=100 * 1024 * 1024, speed='1.0'))
    assert eta.count(':') == 2 and eta.startswith('02:'), eta


def test_eta_edge_cases_return_empty():
    t = DownloadProgressTracker()
    assert t.get_eta_for(_dl(state='finished')) == ''
    assert t.get_eta_for(_dl(percent=0)) == ''
    assert t.get_eta_for(_dl(percent=100)) == ''
    assert t.get_eta_for(_dl(speed='')) == ''
    assert t.get_eta_for(_dl(speed='0')) == ''
    assert t.get_eta_for(_dl(speed='abc')) == ''


def test_multiple_active_downloads_tracked():
    t = DownloadProgressTracker()
    t.update('a.mkv', percentage='10%', downloaded='10', state='running', speed='1.0')
    t.update('b.mkv', percentage='20%', downloaded='20', state='running', speed='1.0')
    assert 'a.mkv' in t.active_downloads and 'b.mkv' in t.active_downloads


def test_is_episode_downloaded_detection(tmp_path, monkeypatch):
    from tui.trackers import _is_episode_downloaded
    from lib.ff.settings import settings

    tv_dir = tmp_path / "downloads"
    tv_dir.mkdir()
    monkeypatch.setattr(settings, "getString", lambda k: str(tv_dir) if k == "tv.download.path" else "")

    # Not exists
    assert not _is_episode_downloaded("Reacher", 2022, 2, 1)

    # Create dummy episode file
    season_dir = tv_dir / "Reacher (2022)" / "Season 2"
    season_dir.mkdir(parents=True)
    ep_file = season_dir / "Reacher.S02E01.PL.1080p..mp4"
    ep_file.write_bytes(b"0" * (2 * 1024 * 1024)) # 2MB

    assert _is_episode_downloaded("Reacher", 2022, 2, 1)

    # If part file exists, it's not finished
    part_file = season_dir / "Reacher.S02E01.PL.1080p..mp4.part"
    part_file.write_bytes(b"0")
    assert not _is_episode_downloaded("Reacher", 2022, 2, 1)

def test_partial_segmented_file_is_not_a_completed_episode(tmp_path, monkeypatch):
    from tui.trackers import _is_episode_downloaded
    from lib.ff.settings import settings
    monkeypatch.setattr(settings, 'getString', lambda key: str(tmp_path) if key == 'tv.download.path' else '')
    folder = tmp_path / 'Reacher (2022)' / 'Season 2'
    folder.mkdir(parents=True)
    movie = folder / 'Reacher.S02E01.mp4'
    movie.write_bytes(b'x' * (2 * 1024 * 1024))
    movie.with_name(movie.name + '.segments.json').write_text('{}')
    assert not _is_episode_downloaded('Reacher', 2022, 2, 1)


def test_state_only_updates_preserve_progress():
    tracker = DownloadProgressTracker()
    tracker.update('a.mkv', '40%', 100, 'running', '2.0')
    tracker.update('a.mkv', state='stopped')
    status = tracker.get_current_status()
    assert status['percent'] == 40 and status['downloaded'] == 100
    assert not tracker.get_active_downloads()
