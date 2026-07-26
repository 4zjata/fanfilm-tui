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
