# -*- coding: utf-8 -*-
"""
Resilient HTTP download engine (pure — no xbmc / SQLite / control).

Replaces the fragile single-shot chunk loop in downloader.py. Downloads survive
mid-transfer connection drops by reconnecting with an HTTP Range from the current
byte offset (auto-resume + auto-retry with backoff), and — when the server
supports ranges — split the file into parallel segments for higher throughput on
hosts that throttle a single connection.

Being dependency-free (stdlib + requests + a few callbacks) makes it unit-testable
against a local flaky HTTP server without the Kodi shim or the download DB.
"""

from __future__ import annotations

import errno
import os
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Literal, Optional, Tuple

import requests
from requests.adapters import HTTPAdapter

try:  # urllib3 ships with requests; ProtocolError is the low-level drop signal
    from urllib3.exceptions import ProtocolError
except Exception:  # pragma: no cover
    ProtocolError = ()

# Exceptions that mean "connection hiccup, retry from current offset"
_RETRYABLE = (
    requests.exceptions.ConnectionError,
    requests.exceptions.ChunkedEncodingError,
    requests.exceptions.ReadTimeout,
    requests.exceptions.Timeout,
    socket.timeout,
    ConnectionError,
)
if ProtocolError:
    _RETRYABLE = _RETRYABLE + (ProtocolError,)

# HTTP statuses that mean the (tokenized) URL is dead → re-resolve, don't retry
_DEAD_URL_STATUSES = {403, 404, 410, 416}


@dataclass
class DownloadConfig:
    max_retries: int = 8            # consecutive errors (since last progress) before giving up
    backoff_base: float = 1.0
    backoff_cap: float = 30.0
    restart_cap: int = 2            # full restarts (server ignored Range / content changed)
    chunk_size: int = 1 << 20       # 1 MiB
    segments: int = 4               # 1 disables segmented downloading
    segment_min_size: int = 32 * (1 << 20)  # only segment files >= 32 MiB
    connect_timeout: float = 10.0
    read_timeout: float = 30.0
    verify_tls: bool = False


@dataclass
class DownloadResult:
    status: Literal["finished", "stopped", "broken"]
    bytes_done: int = 0
    total: int = 0
    error: Optional[str] = None
    attempts: int = 0


ProgressCb = Callable[[int, int, float], None]   # (bytes_done, total, speed_mbps)
CancelCb = Callable[[], bool]
ReResolveCb = Callable[[], Optional[str]]
RetryCb = Callable[[int, str], None]             # (attempt, reason)


class HttpDownloadEngine:
    def __init__(self, url: str, dest: str, headers: Optional[dict], expected_size: int = 0,
                 *, progress_cb: Optional[ProgressCb] = None, cancel_cb: Optional[CancelCb] = None,
                 re_resolve_cb: Optional[ReResolveCb] = None, retry_cb: Optional[RetryCb] = None,
                 config: Optional[DownloadConfig] = None):
        self.url = url
        self.dest = dest
        self._in_headers = dict(headers or {})   # never mutate the caller's dict
        self.expected_size = int(expected_size or 0)
        self.progress_cb = progress_cb
        self.cancel_cb = cancel_cb or (lambda: False)
        self.re_resolve_cb = re_resolve_cb
        self.retry_cb = retry_cb
        self.cfg = config or DownloadConfig()

        self._last_report = 0.0
        self._speed_ref_bytes = 0
        self._speed_ref_time = time.time()

    # -- helpers ---------------------------------------------------------------

    def _make_session(self) -> requests.Session:
        s = requests.Session()
        s.verify = self.cfg.verify_tls
        adapter = HTTPAdapter(pool_connections=2, pool_maxsize=4, max_retries=0)
        s.mount("http://", adapter)
        s.mount("https://", adapter)
        base = dict(self._in_headers)
        # identity so iter_content byte counts match Content-Length / Range offsets
        base.setdefault("Accept-Encoding", "identity")
        s.headers.update(base)
        return s

    def _timeout(self):
        return (self.cfg.connect_timeout, self.cfg.read_timeout)

    def _report(self, bytes_done: int, force: bool = False):
        if not self.progress_cb:
            return
        now = time.time()
        if not force and now - self._last_report < 1.0:
            return
        dt = now - self._speed_ref_time
        speed = ((bytes_done - self._speed_ref_bytes) / (1 << 20) / dt) if dt > 0 else 0.0
        try:
            self.progress_cb(bytes_done, self.expected_size, max(speed, 0.0))
        except Exception:
            pass
        self._last_report = now
        self._speed_ref_bytes = bytes_done
        self._speed_ref_time = now

    def probe(self) -> Tuple[bool, int, str]:
        """Return (supports_ranges, size, content_type) via a 1-byte range GET."""
        s = self._make_session()
        try:
            r = s.get(self.url, headers={"Range": "bytes=0-0"}, stream=True,
                      timeout=self._timeout(), allow_redirects=True)
            ctype = r.headers.get("Content-Type", "")
            supports = r.status_code == 206 and "Content-Range" in r.headers
            size = 0
            cr = r.headers.get("Content-Range", "")
            if "/" in cr:
                tail = cr.rsplit("/", 1)[-1].strip()
                if tail.isdigit():
                    size = int(tail)
            if not size:
                cl = r.headers.get("Content-Length")
                if cl and cl.isdigit() and r.status_code == 200:
                    size = int(cl)
            r.close()
            return supports, size, ctype
        except Exception:
            return False, 0, ""
        finally:
            s.close()

    # -- single-connection resilient loop -------------------------------------

    def run(self) -> DownloadResult:
        """Sequential download with auto-resume/retry. Returns a DownloadResult."""
        session = self._make_session()
        cfg = self.cfg
        restarts = 0
        errors_since_progress = 0
        total_attempts = 0
        current_url = self.url

        # resume from whatever is already on disk
        try:
            offset = os.path.getsize(self.dest) if os.path.exists(self.dest) else 0
        except OSError:
            offset = 0
        # if we have no expected size or offset exceeds it, start clean
        if self.expected_size and offset > self.expected_size:
            offset = 0
        self._speed_ref_bytes = offset

        try:
            while True:
                if self.cancel_cb():
                    return DownloadResult("stopped", offset, self.expected_size, attempts=total_attempts)
                total_attempts += 1
                headers = {}
                if offset > 0:
                    headers["Range"] = f"bytes={offset}-"

                try:
                    resp = session.get(current_url, headers=headers, stream=True,
                                       timeout=self._timeout(), allow_redirects=True)
                except _RETRYABLE as exc:
                    errors_since_progress += 1
                    if errors_since_progress > cfg.max_retries:
                        return DownloadResult("broken", offset, self.expected_size,
                                              error=f"connect failed: {exc!r}", attempts=total_attempts)
                    self._backoff(errors_since_progress)
                    continue

                sc = resp.status_code
                if sc in _DEAD_URL_STATUSES:
                    resp.close()
                    new_url = self._try_reresolve(current_url)
                    if new_url and new_url != current_url:
                        current_url = new_url
                        continue
                    return DownloadResult("broken", offset, self.expected_size,
                                          error=f"link expired (HTTP {sc})", attempts=total_attempts)
                if sc >= 400:
                    resp.close()
                    errors_since_progress += 1
                    if errors_since_progress > cfg.max_retries:
                        return DownloadResult("broken", offset, self.expected_size,
                                              error=f"HTTP {sc}", attempts=total_attempts)
                    self._backoff(errors_since_progress)
                    continue

                # server ignored our Range → must restart from 0
                if offset > 0 and sc == 200:
                    resp.close()
                    restarts += 1
                    if restarts > cfg.restart_cap:
                        return DownloadResult("broken", offset, self.expected_size,
                                              error="server ignores Range", attempts=total_attempts)
                    offset = 0
                    self._truncate()
                    continue

                # content changed under us (206 with a different total)
                if sc == 206 and self.expected_size:
                    cr = resp.headers.get("Content-Range", "")
                    if "/" in cr:
                        tail = cr.rsplit("/", 1)[-1].strip()
                        if tail.isdigit() and int(tail) != self.expected_size:
                            resp.close()
                            restarts += 1
                            if restarts > cfg.restart_cap:
                                return DownloadResult("broken", offset, self.expected_size,
                                                      error="content changed", attempts=total_attempts)
                            offset = 0
                            self._truncate()
                            continue

                # learn size if we didn't know it
                if not self.expected_size:
                    cl = resp.headers.get("Content-Length")
                    if cl and cl.isdigit():
                        self.expected_size = offset + int(cl)

                try:
                    offset, done = self._stream_body(resp, offset, lambda: errors_since_progress)
                    errors_since_progress = 0  # any successful stream chunk resets the counter
                except _CancelledError:
                    return DownloadResult("stopped", offset, self.expected_size, attempts=total_attempts)
                except _DiskFullError as exc:
                    return DownloadResult("broken", offset, self.expected_size,
                                          error=str(exc), attempts=total_attempts)
                except _RETRYABLE as exc:
                    # NOTE: must come before the OSError clause — requests' network
                    # exceptions subclass IOError/OSError, so an OSError-first order
                    # would wrongly swallow retryable drops.
                    errors_since_progress += 1
                    if errors_since_progress > cfg.max_retries:
                        return DownloadResult("broken", offset, self.expected_size,
                                              error=f"stream drop: {exc!r}", attempts=total_attempts)
                    if self.retry_cb:
                        try:
                            self.retry_cb(errors_since_progress, "reconnecting")
                        except Exception:
                            pass
                    self._backoff(errors_since_progress)
                    continue
                except OSError as exc:
                    if getattr(exc, "errno", None) in (errno.ENOSPC, errno.EDQUOT):
                        return DownloadResult("broken", offset, self.expected_size,
                                              error=f"disk full: {exc}", attempts=total_attempts)
                    raise
                finally:
                    resp.close()

                # stream ended cleanly
                if self.expected_size and offset >= self.expected_size:
                    self._report(offset, force=True)
                    return DownloadResult("finished", offset, self.expected_size, attempts=total_attempts)
                if not self.expected_size:
                    # unknown length (chunked) — clean EOF means done
                    self._report(offset, force=True)
                    return DownloadResult("finished", offset, offset, attempts=total_attempts)
                # short read → retry from offset
                errors_since_progress += 1
                if errors_since_progress > cfg.max_retries:
                    return DownloadResult("broken", offset, self.expected_size,
                                          error="short read", attempts=total_attempts)
                self._backoff(errors_since_progress)
        finally:
            session.close()

    def _stream_body(self, resp, offset: int, _err_getter) -> Tuple[int, int]:
        """Stream resp into dest at offset. Returns (new_offset, bytes_written)."""
        mode = "r+b" if (offset > 0 and os.path.exists(self.dest)) else "wb"
        written = 0
        with open(self.dest, mode) as f:
            if offset > 0:
                f.seek(offset)
            for chunk in resp.iter_content(chunk_size=self.cfg.chunk_size):
                if self.cancel_cb():
                    raise _CancelledError()
                if not chunk:
                    continue
                try:
                    f.write(chunk)
                except OSError as exc:
                    if exc.errno in (errno.ENOSPC, errno.EDQUOT):
                        raise _DiskFullError(f"disk full: {exc}")
                    raise
                offset += len(chunk)
                written += len(chunk)
                self._report(offset)
        return offset, written

    # -- segmented (parallel) download ----------------------------------------

    def run_segmented(self) -> DownloadResult:
        """Parallel multi-connection download; falls back to run() when unsuitable."""
        cfg = self.cfg
        if cfg.segments <= 1:
            return self.run()
        supports, size, _ctype = self.probe()
        if not supports or size < cfg.segment_min_size:
            return self.run()
        self.expected_size = size

        # preallocate
        try:
            with open(self.dest, "wb") as f:
                f.truncate(size)
        except OSError:
            return self.run()

        seg_count = cfg.segments
        seg_len = size // seg_count
        segments = []
        for i in range(seg_count):
            start = i * seg_len
            end = size - 1 if i == seg_count - 1 else (start + seg_len - 1)
            segments.append([start, end, start])  # start, end, next_write_pos

        cancel_event = threading.Event()
        progress_lock = threading.Lock()
        done_bytes = [0]
        errors: List[str] = []

        def worker(seg):
            session = self._make_session()
            start, end, _ = seg
            pos = start
            local_errors = 0
            try:
                with open(self.dest, "r+b") as f:
                    while pos <= end:
                        if cancel_event.is_set() or self.cancel_cb():
                            return
                        headers = {"Range": f"bytes={pos}-{end}"}
                        try:
                            resp = session.get(self.url, headers=headers, stream=True,
                                               timeout=self._timeout(), allow_redirects=True)
                            if resp.status_code not in (206, 200):
                                resp.close()
                                local_errors += 1
                                if local_errors > cfg.max_retries:
                                    errors.append(f"seg {start}: HTTP {resp.status_code}")
                                    cancel_event.set()
                                    return
                                self._backoff(local_errors)
                                continue
                            f.seek(pos)
                            for chunk in resp.iter_content(chunk_size=cfg.chunk_size):
                                if cancel_event.is_set() or self.cancel_cb():
                                    resp.close()
                                    return
                                if not chunk:
                                    continue
                                if pos + len(chunk) - 1 > end:
                                    chunk = chunk[: end - pos + 1]
                                f.write(chunk)
                                pos += len(chunk)
                                local_errors = 0
                                with progress_lock:
                                    done_bytes[0] += len(chunk)
                                    self._report(done_bytes[0])
                            resp.close()
                        except _RETRYABLE:
                            local_errors += 1
                            if local_errors > cfg.max_retries:
                                errors.append(f"seg {start}: too many drops")
                                cancel_event.set()
                                return
                            self._backoff(local_errors)
            finally:
                session.close()

        threads = [threading.Thread(target=worker, args=(seg,), daemon=True) for seg in segments]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        if errors:
            return DownloadResult("broken", done_bytes[0], size, error="; ".join(errors[:3]))
        if self.cancel_cb() or cancel_event.is_set():
            return DownloadResult("stopped", done_bytes[0], size)
        try:
            actual = os.path.getsize(self.dest)
        except OSError:
            actual = 0
        if actual == size:
            self._report(size, force=True)
            return DownloadResult("finished", size, size)
        return DownloadResult("broken", actual, size, error="segment size mismatch")

    # -- misc ------------------------------------------------------------------

    def _truncate(self):
        try:
            with open(self.dest, "wb"):
                pass
        except OSError:
            pass

    def _backoff(self, attempt: int):
        delay = min(self.cfg.backoff_base * (2 ** (attempt - 1)), self.cfg.backoff_cap)
        time.sleep(delay)

    def _try_reresolve(self, dead_url: str) -> Optional[str]:
        if not self.re_resolve_cb:
            return None
        try:
            return self.re_resolve_cb()
        except Exception:
            return None


class _CancelledError(Exception):
    pass


class _DiskFullError(Exception):
    pass


def download_file(url: str, dest: str, headers: Optional[dict] = None, expected_size: int = 0,
                  *, progress_cb: Optional[ProgressCb] = None, cancel_cb: Optional[CancelCb] = None,
                  re_resolve_cb: Optional[ReResolveCb] = None, retry_cb: Optional[RetryCb] = None,
                  config: Optional[DownloadConfig] = None) -> DownloadResult:
    """Convenience entry point: segmented when possible, resilient single otherwise."""
    engine = HttpDownloadEngine(
        url, dest, headers, expected_size,
        progress_cb=progress_cb, cancel_cb=cancel_cb,
        re_resolve_cb=re_resolve_cb, retry_cb=retry_cb, config=config,
    )
    cfg = engine.cfg
    if cfg.segments > 1:
        return engine.run_segmented()
    return engine.run()
