# -*- coding: utf-8 -*-
"""
Tests for the resilient HTTP download engine (Etap E).

Uses a local ThreadingHTTPServer "flaky file server" (no network marker, no new
deps) that can honour/ignore Range, drop connections mid-body, return 403, omit
Content-Length, etc. — so we can assert resume/retry/segment behaviour
deterministically.
"""

import errno
import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from lib.ff.http_download import (
    HttpDownloadEngine,
    DownloadConfig,
)

# deterministic body: byte i = i % 251, so any offset error corrupts the hash
BODY = bytes(i % 251 for i in range(2_000_000))  # ~2 MiB
BODY_SHA = hashlib.sha256(BODY).hexdigest()


class _Handler(BaseHTTPRequestHandler):
    # class-level knobs set per test
    mode = "range"          # range | norange | drop | expired | nolength
    drop_after = 300_000    # bytes served before a "drop" closes the socket
    drop_first_n = 1        # how many requests drop before behaving
    _req_count = 0
    _ranges = []
    _lock = threading.Lock()

    def log_message(self, *a):
        pass

    def _range(self):
        rng = self.headers.get("Range")
        if not rng or not rng.startswith("bytes="):
            return None
        spec = rng[len("bytes="):]
        start_s, _, end_s = spec.partition("-")
        start = int(start_s) if start_s else 0
        end = int(end_s) if end_s else len(BODY) - 1
        return start, end

    def do_GET(self):
        cls = type(self)
        with cls._lock:
            cls._req_count += 1
            n = cls._req_count
            cls._ranges.append(self.headers.get("Range"))

        if self.mode == "expired":
            self.send_response(403)
            self.end_headers()
            return

        rng = self._range()

        if self.mode == "norange" or (self.mode == "range_then_norange" and rng != (0, 0)):
            # ignore Range entirely — always 200 full body
            self.send_response(200)
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()
            self.wfile.write(BODY)
            return

        if self.mode == "nolength":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(BODY)
            return

        # range-aware
        start, end = rng if rng else (0, len(BODY) - 1)
        chunk = BODY[start:end + 1]
        if rng:
            self.send_response(206)
            advertised_start = start + 1 if self.mode == "wrong_range" and rng != (0, 0) else start
            self.send_header("Content-Range", f"bytes {advertised_start}-{end}/{len(BODY)}")
        else:
            self.send_response(200)
        empty = self.mode == "empty_range" and rng != (0, 0)
        self.send_header("Content-Length", "0" if empty else str(len(chunk)))
        self.end_headers()

        if empty:
            return

        if self.mode == "drop" and n <= self.drop_first_n:
            # write part then slam the connection
            self.wfile.write(chunk[:self.drop_after])
            try:
                self.connection.close()
            except Exception:
                pass
            return

        try:
            self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            # Cancellation/range fallback intentionally closes some clients.
            pass


@pytest.fixture
def server():
    _Handler._req_count = 0
    _Handler._ranges = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/file"
    httpd.shutdown()
    httpd.server_close()


def _fast_cfg(**kw):
    # zero backoff so tests are quick
    base = dict(backoff_base=0.0, backoff_cap=0.0, segments=1)
    base.update(kw)
    return DownloadConfig(**base)


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_clean_download(server, tmp_path):
    _Handler.mode = "range"
    dest = tmp_path / "out.bin"
    eng = HttpDownloadEngine(server, str(dest), {}, len(BODY), config=_fast_cfg())
    res = eng.run()
    assert res.status == "finished"
    assert _sha(str(dest)) == BODY_SHA


def test_resume_after_mid_drop(server, tmp_path):
    _Handler.mode = "drop"
    _Handler.drop_after = 400_000
    _Handler.drop_first_n = 2  # first two requests drop, then succeed
    dest = tmp_path / "out.bin"
    eng = HttpDownloadEngine(server, str(dest), {}, len(BODY), config=_fast_cfg(max_retries=10, chunk_size=64 * 1024))
    res = eng.run()
    assert res.status == "finished", res.error
    assert _sha(str(dest)) == BODY_SHA
    assert res.attempts >= 3  # retried past the drops
    assert any(r and int(r.split("=")[1].split("-")[0]) > 0 for r in _Handler._ranges), "must resume bytes already written"


def test_permanent_drop_gives_broken(server, tmp_path):
    _Handler.mode = "drop"
    _Handler.drop_after = 100
    _Handler.drop_first_n = 10_000  # always drop
    dest = tmp_path / "out.bin"
    eng = HttpDownloadEngine(server, str(dest), {}, len(BODY), config=_fast_cfg(max_retries=3))
    res = eng.run()
    assert res.status == "broken"


def test_server_ignores_range_restart_cap(server, tmp_path):
    # pre-seed a partial file so the engine sends a Range, which the server ignores
    _Handler.mode = "norange"
    dest = tmp_path / "out.bin"
    dest.write_bytes(BODY[:500_000])
    eng = HttpDownloadEngine(server, str(dest), {}, len(BODY), config=_fast_cfg())
    res = eng.run()
    # norange serves the full body on a 200 → engine truncates & restarts, then finishes
    assert res.status == "finished"
    assert _sha(str(dest)) == BODY_SHA


def test_expired_url_without_reresolve_is_broken(server, tmp_path):
    _Handler.mode = "expired"
    dest = tmp_path / "out.bin"
    eng = HttpDownloadEngine(server, str(dest), {}, len(BODY), config=_fast_cfg())
    res = eng.run()
    assert res.status == "broken"
    assert "expired" in (res.error or "")


def test_expired_url_with_reresolve_recovers(tmp_path):
    # first server 403s; re_resolve points at a second, working server
    _Handler.mode = "expired"
    bad = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=bad.serve_forever, daemon=True).start()
    bad_url = f"http://127.0.0.1:{bad.server_address[1]}/file"

    class _Good(_Handler):
        pass
    _Good.mode = "range"
    good = ThreadingHTTPServer(("127.0.0.1", 0), _Good)
    threading.Thread(target=good.serve_forever, daemon=True).start()
    good_url = f"http://127.0.0.1:{good.server_address[1]}/file"

    dest = tmp_path / "out.bin"
    eng = HttpDownloadEngine(bad_url, str(dest), {}, len(BODY),
                             re_resolve_cb=lambda: good_url, config=_fast_cfg())
    try:
        res = eng.run()
        assert res.status == "finished", res.error
        assert _sha(str(dest)) == BODY_SHA
    finally:
        bad.shutdown()
        good.shutdown()


def test_cancel_stops(server, tmp_path):
    _Handler.mode = "range"
    dest = tmp_path / "out.bin"
    state = {"n": 0}

    def cancel():
        state["n"] += 1
        return state["n"] > 2  # cancel after a couple of chunks

    eng = HttpDownloadEngine(server, str(dest), {}, len(BODY),
                             cancel_cb=cancel, config=_fast_cfg())
    res = eng.run()
    assert res.status == "stopped"


def test_unknown_length_finishes(server, tmp_path):
    _Handler.mode = "nolength"
    dest = tmp_path / "out.bin"
    eng = HttpDownloadEngine(server, str(dest), {}, 0, config=_fast_cfg())
    res = eng.run()
    assert res.status == "finished"
    assert _sha(str(dest)) == BODY_SHA


def test_disk_full_is_broken_no_retry(server, tmp_path, monkeypatch):
    _Handler.mode = "range"
    dest = tmp_path / "out.bin"
    eng = HttpDownloadEngine(server, str(dest), {}, len(BODY), config=_fast_cfg(max_retries=5))

    real_stream = eng._stream_body

    def boom(resp, offset, getter):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(eng, "_stream_body", boom)
    res = eng.run()
    assert res.status == "broken"
    assert res.attempts == 1  # no retry on disk-full


def test_segmented_download(server, tmp_path):
    _Handler.mode = "range"
    dest = tmp_path / "out.bin"
    cfg = DownloadConfig(backoff_base=0.0, backoff_cap=0.0, segments=4,
                         segment_min_size=1024)
    eng = HttpDownloadEngine(server, str(dest), {}, 0, config=cfg)
    res = eng.run_segmented()
    assert res.status == "finished", res.error
    assert _sha(str(dest)) == BODY_SHA


def _segmented_cfg(**kwargs):
    return DownloadConfig(backoff_base=0, backoff_cap=0, segments=4,
                          segment_min_size=1024, chunk_size=64 * 1024, **kwargs)


def test_range_support_disappears_without_corrupting_file(server, tmp_path):
    _Handler.mode = "range_then_norange"
    dest = tmp_path / "out.bin"
    result = HttpDownloadEngine(server, str(dest), {}, config=_segmented_cfg()).run_segmented()
    assert result.status == "finished", result.error
    assert _sha(dest) == BODY_SHA


def test_invalid_range_cannot_be_appended_to_partial_file(server, tmp_path):
    _Handler.mode = "wrong_range"
    dest = tmp_path / "out.bin"
    dest.write_bytes(BODY[:500_000])
    result = HttpDownloadEngine(server, str(dest), {}, len(BODY), config=_fast_cfg()).run()
    assert result.status == "broken"
    assert dest.read_bytes() == BODY[:500_000]


def test_worker_failure_never_reports_finished(server, tmp_path, monkeypatch):
    _Handler.mode = "range"
    dest = tmp_path / "out.bin"
    engine = HttpDownloadEngine(server, str(dest), {}, config=_segmented_cfg())
    make_session = engine._make_session

    def fail_worker():
        if threading.current_thread() is not threading.main_thread():
            raise OSError(errno.ENOSPC, "No space left on device")
        return make_session()

    monkeypatch.setattr(engine, "_make_session", fail_worker)
    result = engine.run_segmented()
    assert result.status == "broken"
    assert result.bytes_done == 0
    assert "OSError" in result.error


def test_empty_segment_is_bounded(server, tmp_path):
    _Handler.mode = "empty_range"
    dest = tmp_path / "out.bin"
    result = HttpDownloadEngine(server, str(dest), {}, config=_segmented_cfg(max_retries=2)).run_segmented()
    assert result.status == "broken"
    assert result.bytes_done == 0
    assert _Handler._req_count <= 13


def test_segmented_cancel_and_resume_preserves_ranges(server, tmp_path):
    _Handler.mode = "range"
    dest = tmp_path / "out.bin"
    state = {"cancel": False}

    def progress(done, total, speed):
        state["cancel"] = done > 0

    first = HttpDownloadEngine(server, str(dest), {}, progress_cb=progress,
                               cancel_cb=lambda: state["cancel"], config=_segmented_cfg()).run_segmented()
    assert first.status == "stopped"
    assert 0 < first.bytes_done < len(BODY)
    marker = dest.with_name(dest.name + ".segments.json")
    assert marker.exists()
    before = len(_Handler._ranges)
    second = HttpDownloadEngine(server, str(dest), {}, config=_segmented_cfg()).run_segmented()
    assert second.status == "finished", second.error
    assert _sha(dest) == BODY_SHA
    assert not marker.exists()
    starts = {i * (len(BODY) // 4) for i in range(4)}
    assert any(r and int(r.split("=")[1].split("-")[0]) not in starts
               for r in _Handler._ranges[before:] if r != "bytes=0-0")


def test_completed_file_does_not_request_out_of_bounds_range(server, tmp_path):
    _Handler.mode = "range"
    dest = tmp_path / "out.bin"
    dest.write_bytes(BODY)
    result = HttpDownloadEngine(server, str(dest), {}, len(BODY), config=_fast_cfg()).run()
    assert result.status == "finished"
    assert _Handler._req_count == 0
