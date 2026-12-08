"""Real transfers must agree with SQLite and the UI tracker."""
import hashlib
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from lib.ff import control, downloader
from tui import trackers

BODY = b'0123456789abcdef' * 131072


@pytest.fixture
def transfer(tmp_path, monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.send_response(405)
            self.end_headers()

        def do_GET(self):
            if self.path == '/expired':
                self.send_response(403)
                self.end_headers()
                return
            start, end = 0, len(BODY) - 1
            range_value = self.headers.get('Range')
            if range_value:
                start, _, last = range_value.removeprefix('bytes=').partition('-')
                start, end = int(start), int(last) if last else end
            self.send_response(206 if range_value else 200)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Content-Length', str(end - start + 1))
            if range_value:
                self.send_header('Content-Range', f'bytes {start}-{end}/{len(BODY)}')
            self.end_headers()
            try:
                self.wfile.write(BODY[start:end + 1])
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    tracker = trackers.DownloadProgressTracker()
    monkeypatch.setattr(trackers, 'dl_tracker', tracker)
    monkeypatch.setattr(control, 'downloadsFile', str(tmp_path / 'downloads.db'))
    monkeypatch.setattr(downloader, '_progress_listeners', [trackers.custom_dl_update])
    monkeypatch.setattr(downloader, 'post_process_audio_mapping', lambda *a: None)
    yield f'http://127.0.0.1:{server.server_address[1]}', tmp_path / 'video.mp4', tracker
    server.shutdown()
    server.server_close()
    thread.join(timeout=1)


def record():
    with downloader.database_connection(control.downloadsFile) as connection:
        return connection.execute('SELECT state, downloaded, filesize FROM download_manager WHERE filename=?', ('sample',)).fetchone()


def test_finished_transfer_is_persisted_and_head_falls_back_to_get(transfer):
    base, dest, tracker = transfer
    probe = downloader.getResponse(base + '/file', {}, 0, requests_test_only=True)
    assert probe.status_code == 206
    assert downloader.MyAddon._get_content_length(probe) == len(BODY)
    result = downloader._start_download_process(base + '/file', str(dest), 'sample', {}, len(BODY), 0, 'test-download', False, blocking=True)
    assert result.status == 'finished'
    assert hashlib.sha256(dest.read_bytes()).digest() == hashlib.sha256(BODY).digest()
    assert record() == ('finished', len(BODY), len(BODY))
    assert tracker.get_history()[0]['state'] == 'finished'
    assert not tracker.get_active_downloads()


def test_cancelled_transfer_keeps_real_progress_and_resumes(transfer, monkeypatch):
    base, dest, tracker = transfer
    cancel = threading.Event()
    downloader.register_progress_listener(lambda name, percent, done, state, speed: cancel.set() if done and state == 'running' else None)
    result = downloader._perform_download(base + '/file', str(dest), 'sample', {}, len(BODY), 0, 'test-download', cancel_cb=cancel.is_set)
    assert result.status == 'stopped'
    assert 0 < result.bytes_done < len(BODY)
    assert record() == ('stopped', result.bytes_done, len(BODY))
    assert tracker.get_history()[0]['downloaded'] == result.bytes_done
    monkeypatch.setattr(downloader, '_progress_listeners', [trackers.custom_dl_update])
    resumed = downloader._perform_download(base + '/file', str(dest), 'sample', {}, len(BODY), result.bytes_done, 'test-download')
    assert resumed.status == 'finished'
    assert dest.read_bytes() == BODY
    assert record() == ('finished', len(BODY), len(BODY))


def test_expired_transfer_has_a_terminal_failure_state(transfer):
    base, dest, tracker = transfer
    result = downloader._perform_download(base + '/expired', str(dest), 'sample', {}, len(BODY), 0, 'test-download')
    assert result.status == 'broken'
    assert record() == ('broken', 0, len(BODY))
    assert tracker.get_history()[0]['state'] == 'broken'
    assert not tracker.get_active_downloads()


def test_refresh_callback_replaces_expired_url(transfer):
    base, dest, _ = transfer
    result = downloader._perform_download(base + '/expired', str(dest), 'sample', {}, len(BODY), 0, 'test-download',
        re_resolve_cb=lambda: base + '/file|Referer=http%3A%2F%2Fexample.org%2F')
    assert result.status == 'finished'
    assert dest.read_bytes() == BODY


def test_output_reader_cancels_a_silent_downloader_process():
    process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdout=subprocess.PIPE, text=True)
    start = time.monotonic()
    assert list(downloader._process_lines(process, process.stdout, lambda: time.monotonic() - start > 0.1)) == []
    assert process.poll() is not None
    assert time.monotonic() - start < 2


def test_history_restores_interrupted_jobs_as_stopped(transfer):
    _, dest, _ = transfer
    downloader.prepareDatabase()
    downloader.insertIntoDb('sample', len(BODY), '50%', 1048576, True, 'running', '1.0', 'http://example.org/video', '{}', str(dest), 'old-process')
    restored = trackers.DownloadProgressTracker()
    restored.restore_history()
    assert restored.get_history()[0]['state'] == 'stopped'
    assert record() == ('stopped', 1048576, len(BODY))
