"""Profile upgrades, concurrent writes and failed saves must preserve user choices."""
import threading
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import pytest

from lib.native import addon
from lib.fake import fake_api


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(fake_api, 'SETTINGS', {})
    root = tmp_path / 'addon'
    (root / 'resources').mkdir(parents=True)
    (root / 'resources/settings.xml').write_text('''<settings>
      <setting id="enabled" type="bool" default="true"/>
      <setting id="count" type="integer"><default>7</default></setting>
      <setting id="name" type="string" default="default"/>
    </settings>''')
    path = tmp_path / 'profile/settings.xml'
    addon.Settings._create(path, source_addon_path=root)
    return addon.Settings(path, addon_path=root)


def test_legacy_and_v2_defaults(store):
    assert store.getBool('enabled') is True
    assert store.getInt('count') == 7
    assert store.getString('name') == 'default'
    assert store._path.stat().st_mode & 0o777 == 0o600


def test_old_blank_values_use_defaults_and_explicit_false_survives(store):
    store._path.write_text('<settings><setting id="enabled"/><setting id="count"/></settings>')
    loaded = addon.Settings(store._path, addon_path=store._path.parent.parent / 'addon')
    assert loaded.getBool('enabled') is True
    assert loaded.getInt('count') == 7
    loaded.setBool('enabled', False)
    assert loaded.getBool('enabled') is False
    assert addon.Settings(loaded._path).getBool('enabled') is False


def test_repeated_addon_construction_keeps_settings_instance(monkeypatch, tmp_path):
    monkeypatch.setattr(addon.Addon, '_instances', {})
    monkeypatch.setattr(addon.Addon, '_current', None)
    monkeypatch.setattr(fake_api, 'KODI_PATH', tmp_path)
    first = addon.Addon()
    settings = first.getSettings()
    assert addon.Addon() is first
    assert addon.Addon('plugin.video.fanfilm').getSettings() is settings


def test_typed_manager_setter_does_not_deadlock():
    from lib.ff.settings import settings
    errors = []

    def write():
        try:
            settings.setBool('tui.test.lock', False)
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=write, daemon=True)
    worker.start()
    worker.join(timeout=2)
    assert not worker.is_alive(), 'settings setter deadlocked'
    assert not errors
    assert settings.getBool('tui.test.lock') is False


def test_failed_atomic_save_preserves_disk_and_memory(store, monkeypatch):
    original = store._path.read_bytes()
    replace = addon.os.replace

    def fail(source, destination):
        if destination == store._path:
            raise OSError('disk write denied')
        return replace(source, destination)

    monkeypatch.setattr(addon.os, 'replace', fail)
    with pytest.raises(OSError, match='denied'):
        store.setString('name', 'lost')
    assert store._path.read_bytes() == original
    assert store.getString('name') == 'default'
    assert not list(store._path.parent.glob('.settings-*'))


def test_concurrent_writes_keep_all_settings_and_private_backup(store):
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: store.setString(f'worker.{i}', str(i)), range(12)))
    values = {node.get('id'): node.text for node in ET.parse(store._path).getroot()}
    assert all(values[f'worker.{i}'] == str(i) for i in range(12))
    assert store._path.stat().st_mode & 0o777 == 0o600
    assert store._path.with_suffix('.xml.bak').stat().st_mode & 0o777 == 0o600
