"""Manifest downloads must fetch media fragments and retain exact byte counts."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

import pytest

from lib.ff import control, downloader
from tui import trackers


@pytest.mark.parametrize('backend', ['yt-dlp', 'ffmpeg'])
@pytest.mark.parametrize('format_name, extension, fragment_extension', [('dash', '.mpd', '.m4s'), ('hls', '.m3u8', '.ts')])
def test_manifest_download_produces_audio_and_video(backend, format_name, extension, fragment_extension, tmp_path, monkeypatch):
    ffmpeg = shutil.which('ffmpeg')
    ffprobe = shutil.which('ffprobe')
    ytdlp = Path(sys.executable).with_name('yt-dlp')
    if not ytdlp.is_file():
        ytdlp = Path(shutil.which('yt-dlp') or '/nonexistent/yt-dlp')
    if not ffmpeg or not ffprobe or (backend == 'yt-dlp' and not ytdlp.is_file()):
        pytest.skip('ffmpeg, ffprobe and the selected downloader are required')

    media = tmp_path / 'media'
    media.mkdir()
    manifest = media / f'clip{extension}'
    command = [
        ffmpeg, '-hide_banner', '-loglevel', 'error',
        '-f', 'lavfi', '-i', 'color=c=black:s=32x32:r=10',
        '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=mono',
        '-t', '1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
        '-f', format_name,
    ]
    if format_name == 'hls':
        command.extend(['-hls_time', '0.5', '-hls_list_size', '0'])
    generated = subprocess.run([*command, str(manifest)], capture_output=True, text=True, timeout=20)
    assert generated.returncode == 0, generated.stderr
    requested = []

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def guess_type(self, path):
            if path.endswith(extension):
                return 'application/octet-stream'
            return super().guess_type(path)

        def do_GET(self):
            if self.headers.get('Cookie') != 'paired=fixture':
                self.send_error(403)
                return
            requested.append(self.path)
            super().do_GET()

    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(media)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    tracker = trackers.DownloadProgressTracker()
    monkeypatch.setattr(trackers, 'dl_tracker', tracker)
    monkeypatch.setattr(control, 'downloadsFile', str(tmp_path / 'downloads.db'))
    monkeypatch.setattr(downloader, '_progress_listeners', [trackers.custom_dl_update])
    original_which = shutil.which
    monkeypatch.setattr(shutil, 'which', lambda name: (str(ytdlp) if backend == 'yt-dlp' else None)
                        if name == 'yt-dlp' else original_which(name))
    original_setting = downloader.settings.getString
    monkeypatch.setattr(downloader.settings, 'getString', lambda key: str(tmp_path / 'output')
                        if key == 'movie.download.path' else original_setting(key))
    transcript = []
    original_process_lines = downloader._process_lines

    def capture_process_lines(*args):
        for line in original_process_lines(*args):
            transcript.append(line)
            yield line

    monkeypatch.setattr(downloader, '_process_lines', capture_process_lines)
    started = time.monotonic()
    url = f'isa+http://127.0.0.1:{server.server_address[1]}/clip{extension}?token=fixture|Cookie=paired%3Dfixture'
    try:
        downloader.download('sample', '2026', '', '', url, blocking=True,
                            cancel_cb=lambda: time.monotonic() - started > 20)
        with downloader.database_connection(control.downloadsFile) as connection:
            row = connection.execute('SELECT dest, state, downloaded, filesize FROM download_manager WHERE filename=?',
                                     ('sample',)).fetchone()
        assert row is not None and row[1] == 'finished', (row, ''.join(transcript[-20:]))
        output = Path(row[0])
        assert output.suffix == '.mp4'
        assert row[2] == row[3] == output.stat().st_size > manifest.stat().st_size
        assert tracker.get_history()[0]['downloaded'] == output.stat().st_size
        assert not tracker.get_active_downloads()
        inspected = subprocess.run([ffprobe, '-v', 'error', '-show_streams', '-of', 'json', str(output)],
                                   capture_output=True, text=True, timeout=10)
        assert inspected.returncode == 0, inspected.stderr
        assert {stream['codec_type'] for stream in json.loads(inspected.stdout)['streams']} == {'video', 'audio'}
        assert any(extension in path for path in requested)
        assert len([path for path in requested if fragment_extension in path]) >= (2 if format_name == 'dash' else 1)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)
