"""Exercise the browser bridge over real localhost HTTP, including hostile requests."""
import json
import re

import pytest
import requests

from tui import environment
from tui import server as bridge
from lib.fake import fake_api


class MemorySettings:
    def __init__(self):
        self.values = {}

    def getString(self, name):
        return self.values.get(name, '')

    def set(self, name, value):
        self.values[name] = value


@pytest.fixture
def local_bridge(tmp_path, monkeypatch):
    store = MemorySettings()
    mapping = {
        'example.org': {'cf_clearance': 'example.cookies_cf', ':user_agent': 'example.user_agent'},
        'www.example.org': {'cf_clearance': 'example.cookies_cf'},
        'imdb.com': {':imdb_user_id': ('imdb.user', 'append')},
        'netmirror.gg': {'otp_code': 'netmirror.otp_code'},
        re.compile(r'player\d+\.example\.org'): {'session': 'example.session'},
    }
    addon_dir = tmp_path / 'addon'
    (addon_dir / 'web/mod').mkdir(parents=True)
    (addon_dir / 'web/index.html').write_text('__FANFILM_AUTH_TOKEN__ __FANFILM_BASE_URL__')
    (addon_dir / 'web/mod/fanfilm.user.js').write_text('__FANFILM_AUTH_TOKEN__ __FANFILM_BASE_URL__')
    secret = tmp_path / 'private.xml'
    secret.write_text('not-a-public-file')
    (addon_dir / 'web/mod/private.xml').symlink_to(secret)
    monkeypatch.setattr(environment, 'ADDON_DIR', addon_dir)
    monkeypatch.setattr(fake_api, 'KODI_PATH', tmp_path / 'profile')
    monkeypatch.setattr(bridge, 'settings', store)
    monkeypatch.setattr(bridge.CloudflareCookieHandler, '_cookie_map', staticmethod(lambda: mapping))
    instance = bridge.CloudflareServer(port=0)
    assert instance.start()
    yield instance, store
    instance.stop()


def request(instance, method, path, *, auth=True, **kwargs):
    headers = kwargs.pop('headers', {})
    if auth:
        headers['Authorization'] = f'Bearer {instance.server.auth_token}'
    return requests.request(method, instance.server.base_url + path, headers=headers, timeout=3, **kwargs)


def test_pairing_is_local_private_and_persistent(local_bridge):
    instance, _ = local_bridge
    assert instance.server.server_address[0] == '127.0.0.1'
    token = instance.server.auth_token
    for path in ('/', '/mod/fanfilm.user.js'):
        response = request(instance, 'GET', path, auth=False)
        assert response.status_code == 200
        assert token in response.text
        assert '__FANFILM_' not in response.text
        assert response.headers['Cache-Control'] == 'no-store'
        assert 'frame-ancestors' in response.headers['Content-Security-Policy']
    token_file = fake_api.KODI_PATH / 'userdata/addon_data/plugin.video.fanfilm/browser-token.txt'
    assert token_file.stat().st_mode & 0o777 == 0o600
    assert bridge.CloudflareServer._auth_token() == token


def test_credentials_require_bearer_and_reject_cross_site(local_bridge):
    instance, _ = local_bridge
    response = request(instance, 'GET', '/credentials', auth=False)
    assert response.status_code == 401
    assert instance.server.auth_token not in response.text
    for headers in ({'Origin': 'https://evil.example'}, {'Sec-Fetch-Site': 'cross-site'}, {'Host': 'evil.example'}):
        assert request(instance, 'GET', '/', headers=headers).status_code == 403
        assert request(instance, 'POST', '/credentials', headers=headers, json={'settings': []}).status_code == 403


def test_traversal_and_symlinks_never_expose_private_files(local_bridge):
    instance, _ = local_bridge
    for path in ('/mod/%2e%2e/%2e%2e/private.xml', '/mod/private.xml', '/addon/resources/settings.xml'):
        response = request(instance, 'GET', path)
        assert response.status_code == 404
        assert 'not-a-public-file' not in response.text


def test_cookie_updates_authenticate_and_preserve_user_agent(local_bridge, capsys):
    instance, store = local_bridge
    payload = {'host': 'example.org', 'cookies': [{'name': 'cf_clearance', 'value': 'secret-cookie'}], 'user_agent': 'Browser/1.0'}
    assert request(instance, 'POST', '/cookies', auth=False, json=payload).status_code == 401
    assert store.values == {}
    response = request(instance, 'POST', '/cookies', json=payload, headers={'Origin': 'https://example.org'})
    assert response.status_code == 200
    assert response.headers['Access-Control-Allow-Origin'] == 'https://example.org'
    assert store.values['example.cookies_cf'] == 'secret-cookie'
    assert store.values['example.cf_clearance'] == 'secret-cookie'
    assert store.values['example.user_agent'] == 'Browser/1.0'
    assert 'secret-cookie' not in capsys.readouterr().out


def test_append_bindings_and_deduplicated_credentials(local_bridge):
    instance, store = local_bridge
    for user in ('ur123', 'ur456', 'ur123'):
        response = request(instance, 'POST', '/cookies', json={'host': 'imdb.com', 'imdb_user_id': user})
        assert response.status_code == 200
    assert store.values['imdb.user'] == 'ur123,ur456'
    names = [entry['name'] for entry in request(instance, 'GET', '/credentials').json()['settings']]
    assert len(names) == len(set(names))


def test_otp_is_redeemed_immediately(local_bridge, monkeypatch):
    from lib.sources.en.netmirror import source
    calls = []
    monkeypatch.setattr(source, 'prefetch_otp_token', lambda: calls.append(True))
    instance, _ = local_bridge
    response = request(instance, 'POST', '/cookies', json={'host': 'netmirror.gg', 'cookies': [{'name': 'otp_code', 'value': '123456'}]})
    assert response.status_code == 200
    assert calls == [True]


def test_invalid_and_oversized_requests_do_not_change_settings(local_bridge):
    instance, store = local_bridge
    bad_payloads = [[], {'host': 'unknown.org'}, {'host': 'example.org', 'cookies': [42]},
                    {'host': 'example.org', 'cookies': [{'name': 'cf_clearance', 'value': 42}]}]
    for payload in bad_payloads:
        assert request(instance, 'POST', '/cookies', json=payload).status_code == 400
    assert request(instance, 'POST', '/cookies', data='bad', headers={'Content-Type': 'text/plain'}).status_code == 415
    assert request(instance, 'POST', '/cookies', data='x' * (bridge.MAX_BODY_BYTES + 1), headers={'Content-Type': 'application/json'}).status_code == 413
    assert request(instance, 'POST', '/credentials', json={'settings': [{'name': 'tmdb.api_key', 'value': 'x'}]}).status_code == 400
    assert store.values == {}


def test_failed_saves_are_reported(local_bridge, monkeypatch):
    instance, store = local_bridge
    def fail(*args):
        raise OSError('read-only')
    monkeypatch.setattr(store, 'set', fail)
    response = request(instance, 'POST', '/credentials', json={'settings': [{'name': 'example.user_agent', 'value': 'Browser'}]})
    assert response.status_code == 500


def test_preflight_only_accepts_known_origins_and_server_stops(local_bridge):
    instance, _ = local_bridge
    response = request(instance, 'OPTIONS', '/cookies', auth=False, headers={'Origin': 'https://example.org'})
    assert response.status_code == 204
    assert '*' not in response.headers['Access-Control-Allow-Origin']
    assert request(instance, 'OPTIONS', '/cookies', headers={'Origin': 'https://evil.example'}).status_code == 403
    thread = instance.thread
    instance.stop()
    assert not thread.is_alive()
