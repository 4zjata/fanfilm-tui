"""Authenticated browser bridge bound to the local machine."""
from __future__ import annotations

import http.server
import json
import mimetypes
import os
import re
import secrets
import socketserver
import threading
import urllib.parse
from fnmatch import fnmatch
from pathlib import Path

from lib.ff.settings import settings
from lib.fake import fake_api


MAX_BODY_BYTES = 1 << 20


class CloudflareCookieHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _host_allowed(self):
        return self.headers.get("Host", "").lower() in self.server.allowed_hosts

    def _local_request(self):
        origin = self.headers.get("Origin")
        return (not origin or origin in self.server.local_origins) and self.headers.get(
            "Sec-Fetch-Site", "none"
        ) in ("none", "same-origin", "same-site")

    def _origin_allowed(self):
        origin = self.headers.get("Origin")
        if not origin or origin in self.server.local_origins:
            return True
        try:
            parsed = urllib.parse.urlsplit(origin)
            return (
                parsed.scheme in ("http", "https")
                and not parsed.username
                and parsed.port in (None, 80, 443)
                and any(self._matches(parsed.hostname or "", host) for host in self._cookie_map())
            )
        except ValueError:
            return False

    @staticmethod
    def _matches(host, definition):
        return fnmatch(host.lower(), definition.lower()) if isinstance(definition, str) else bool(definition.fullmatch(host))

    @staticmethod
    def _cookie_map():
        from const import const
        return const.tune.service.web_server.cookies

    @staticmethod
    def _binding(specification):
        return (specification[0], True) if isinstance(specification, tuple) else (specification, False)

    def _authenticated(self):
        supplied = self.headers.get("Authorization", "").encode("utf-8")
        expected = f"Bearer {self.server.auth_token}".encode("ascii")
        return secrets.compare_digest(supplied, expected)

    def _reply(self, status, body=b"", content_type="application/json; charset=utf-8", *, cors=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        if cors and (origin := self.headers.get("Origin")) and self._origin_allowed():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json(self, status, data, *, cors=False):
        self._reply(status, json.dumps(data).encode("utf-8"), cors=cors)

    def _authorize(self, *, cookies=False):
        if not self._host_allowed() or not (self._origin_allowed() if cookies else self._local_request()):
            self._json(403, {"error": "Origin or host rejected"})
            return False
        if not self._authenticated():
            self._json(401, {"error": "Install the userscript from the local FanFilm browser page"}, cors=cookies)
            return False
        return True

    def do_OPTIONS(self):
        if not self._host_allowed() or not self._origin_allowed() or self.path not in ("/cookie", "/cookies", "/credentials"):
            self._json(403, {"error": "Origin or host rejected"})
            return
        self._reply(204, cors=True)

    def _read_json(self):
        length = self.headers.get("Content-Length")
        if length is None:
            self._json(411, {"error": "Content-Length required"})
            return None
        try:
            size = int(length)
        except ValueError:
            self._json(400, {"error": "Invalid Content-Length"})
            return None
        if size < 0 or size > MAX_BODY_BYTES or self.headers.get("Transfer-Encoding"):
            self._json(413, {"error": "Request too large"})
            return None
        if self.headers.get_content_type() != "application/json":
            self._json(415, {"error": "JSON required"})
            return None
        try:
            self.connection.settimeout(5)
            raw = self.rfile.read(size)
            data = json.loads(raw.decode("utf-8"))
            if len(raw) != size or not isinstance(data, dict):
                raise ValueError("JSON object required")
            return data
        except (ValueError, UnicodeError):
            self._json(400, {"error": "Invalid JSON"})
        except TimeoutError:
            self._json(408, {"error": "Request timed out"})
        return None

    @staticmethod
    def _after_updates(updates):
        if updates.get("netmirror.otp_code"):
            from lib.sources.en.netmirror import source
            source.prefetch_otp_token()

    def do_POST(self):
        cookies = self.path in ("/cookie", "/cookies")
        if not cookies and self.path != "/credentials":
            self._json(404, {"error": "Unknown endpoint"})
            return
        if not self._authorize(cookies=cookies):
            return
        data = self._read_json()
        if data is None:
            return
        try:
            if cookies:
                host = data.get("host")
                cookie_items = data.get("cookies", [])
                ua = data.get("user_agent", data.get("userAgent"))
                if not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host):
                    raise ValueError("Invalid host")
                if ua is not None and (not isinstance(ua, str) or len(ua) > 4096):
                    raise ValueError("Invalid user agent")
                if not isinstance(cookie_items, list) or len(cookie_items) > 200:
                    raise ValueError("Invalid cookies")
                values = {}
                for item in cookie_items:
                    if not isinstance(item, dict):
                        raise ValueError("Invalid cookie")
                    name, value = item.get("name"), item.get("value")
                    if not isinstance(name, str) or not isinstance(value, str) or len(value) > 8192:
                        raise ValueError("Invalid cookie")
                    values[name] = value
                updates = {}
                supported_value = False
                for definition, mapping in self._cookie_map().items():
                    if self._matches(host, definition):
                        for name, specification in mapping.items():
                            setting_name, append = self._binding(specification)
                            value = ua if name in (":UA", ":user_agent") else data.get(name[1:]) if name.startswith(":") else values.get(name)
                            if value is not None:
                                supported_value = True
                                if not isinstance(value, str) or len(value) > 8192:
                                    raise ValueError("Invalid value")
                                if append:
                                    existing = [v.strip() for v in settings.getString(setting_name).split(',') if v.strip()]
                                    if not value or value in existing:
                                        continue
                                    value = ','.join([*existing, value])
                                updates[setting_name] = value
                                if setting_name.endswith(".cookies_cf"):
                                    updates[setting_name.replace(".cookies_cf", ".cf_clearance")] = value
                                elif setting_name.endswith(".cf_clearance"):
                                    updates[setting_name.replace(".cf_clearance", ".cookies_cf")] = value
                if not updates and not supported_value:
                    raise ValueError("No supported cookies for this host")
                changed = any(settings.getString(name) != value for name, value in updates.items())
                for name, value in updates.items():
                    settings.set(name, value)
                if changed or data.get("forced_by_user"):
                    self._after_updates(updates)
                if (changed or data.get("forced_by_user")) and self.server.app is not None:
                    self.server.app.call_from_thread(
                        self.server.app.notify, f"Zaktualizowano dane dla {host}", severity="information"
                    )
                self._json(200, {"status": "ok"}, cors=True)
            else:
                allowed = {self._binding(specification)[0] for mapping in self._cookie_map().values() for specification in mapping.values()}
                items = data.get("settings", [])
                if not isinstance(items, list) or len(items) > 200:
                    raise ValueError("Invalid settings")
                updates = {}
                from lib.ff.source_utils import extract_cookie
                for item in items:
                    if not isinstance(item, dict) or item.get("name") not in allowed:
                        raise ValueError("Unknown setting")
                    value = item.get("value", "")
                    if not isinstance(value, str) or len(value) > 8192:
                        raise ValueError("Invalid value")
                    name = item["name"]
                    cookie_name = next(key for mapping in self._cookie_map().values() for key, specification in mapping.items() if self._binding(specification)[0] == name)
                    updates[name] = extract_cookie(cookie=value, cookie_name=cookie_name) if not cookie_name.startswith(":") else value
                for name, value in updates.items():
                    settings.set(name, value)
                self._after_updates(updates)
                self._json(200, self._credentials())
        except (ValueError, TypeError, KeyError) as exc:
            self._json(400, {"error": str(exc)}, cors=cookies)
        except OSError:
            self._json(500, {"error": "Could not save settings"}, cors=cookies)

    def _credentials(self):
        fields = {}
        for host, mapping in self._cookie_map().items():
            for cookie, specification in mapping.items():
                name, _ = self._binding(specification)
                if name not in fields:
                    fields[name] = {"name": name, "value": settings.getString(name), "section": str(host), "cookie": cookie,
                                    "label": "User agent" if cookie in (":UA", ":user_agent") else "Ciasteczko Cloudflare" if cookie == "cf_clearance" else cookie.lstrip(":").replace("_", " ").title()}
        return {"settings": list(fields.values())}

    def do_GET(self):
        if not self._host_allowed() or not self._local_request():
            self._json(403, {"error": "Origin or host rejected"})
            return
        request_path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if request_path == "/credentials":
            if self._authorize():
                self._json(200, self._credentials())
            return
        root = self.server.addon_dir
        if request_path in ("/", "/index.html"):
            base, relative = root / "web", "index.html"
        elif request_path.startswith(("/static/", "/mod/")):
            base, relative = root / "web", request_path.lstrip("/")
        elif request_path in ("/addon/icon.png", "/addon/fanart.jpg", "/addon/fanart.png"):
            base, relative = root, request_path.rsplit("/", 1)[-1]
        else:
            self._json(404, {"error": "Unknown resource"})
            return
        try:
            target = (base / relative).resolve()
            if not target.is_relative_to(base.resolve()) or not target.is_file():
                self._json(404, {"error": "Unknown resource"})
                return
            body = target.read_bytes()
            if target.name in ("index.html", "fanfilm.user.js"):
                body = body.replace(b"__FANFILM_AUTH_TOKEN__", self.server.auth_token.encode("ascii"))
                body = body.replace(b"__FANFILM_BASE_URL__", self.server.base_url.encode("ascii"))
            content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self._reply(200, body, content_type)
        except (OSError, ValueError):
            self._json(404, {"error": "Unknown resource"})


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class CloudflareServer:
    def __init__(self, app=None, port=8663):
        self.app, self.port = app, port
        self.server = self.thread = None

    @staticmethod
    def _auth_token():
        path = fake_api.KODI_PATH / "userdata/addon_data/plugin.video.fanfilm/browser-token.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            token = path.read_text().strip()
            if re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
                os.chmod(path, 0o600)
                return token
        except OSError:
            pass
        token = secrets.token_urlsafe(32)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(token)
        return token

    def start(self):
        from tui.environment import ADDON_DIR
        try:
            token = self._auth_token()
            self.server = ThreadedHTTPServer(("127.0.0.1", self.port), CloudflareCookieHandler)
            self.port = self.server.server_address[1]
            self.server.app = self.app
            self.server.auth_token = token
            self.server.addon_dir = ADDON_DIR
            self.server.base_url = f"http://127.0.0.1:{self.port}"
            self.server.allowed_hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
            self.server.local_origins = {f"http://{host}" for host in self.server.allowed_hosts}
            self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
            self.thread.start()
            return True
        except OSError as exc:
            if self.server is not None:
                self.server.server_close()
                self.server = None
            if self.app is not None:
                self.app.notify(f"Pomocnik przeglądarki nie został uruchomiony: {exc}", severity="warning")
            return False

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            if self.thread is not None:
                self.thread.join(timeout=1)
            self.server = self.thread = None
