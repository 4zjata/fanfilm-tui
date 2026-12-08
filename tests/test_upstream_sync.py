"""Upstream preparation must be verified, reviewable, and preserve fork work."""
import hashlib
import io
import stat
import zipfile

import pytest

from scripts import sync_upstream as sync


def write(root, name, content):
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def test_archive_checksum_is_verified_before_cache_write(tmp_path, monkeypatch):
    monkeypatch.setattr(sync.urllib.request, 'urlopen', lambda *a, **kw: io.BytesIO(b'wrong archive'))
    record = {'commit': 'a' * 40, 'version': '1', 'sha256': 'b' * 64}
    with pytest.raises(ValueError, match='checksum'):
        sync.fetch_archive(record, tmp_path)
    assert not list(tmp_path.iterdir())


def test_bad_cached_archive_is_never_used(tmp_path):
    record = {'sha256': 'b' * 64}
    (tmp_path / (record['sha256'] + '.zip')).write_bytes(b'bad')
    with pytest.raises(ValueError, match='Cached archive checksum'):
        sync.fetch_archive(record, tmp_path)


def test_verified_cache_needs_no_network(tmp_path, monkeypatch):
    content = b'cached archive'
    record = {'sha256': hashlib.sha256(content).hexdigest()}
    cached = tmp_path / (record['sha256'] + '.zip')
    cached.write_bytes(content)
    monkeypatch.setattr(sync.urllib.request, 'urlopen', lambda *a, **kw: pytest.fail('unexpected network access'))
    assert sync.fetch_archive(record, tmp_path) == cached


@pytest.mark.parametrize('name', ['../escape', '/escape', 'plugin.video.fanfilm/../../escape', 'plugin.video.fanfilm\\escape', 'other/addon.xml'])
def test_unsafe_archives_are_rejected_before_any_extraction(tmp_path, name):
    archive = tmp_path / 'test.zip'
    with zipfile.ZipFile(archive, 'w') as zipped:
        zipped.writestr('plugin.video.fanfilm/addon.xml', 'safe')
        zipped.writestr(name, 'unsafe')
    destination = tmp_path / 'out'
    with pytest.raises(ValueError, match='Unsafe archive member'):
        sync.extract_archive(archive, destination)
    assert not destination.exists()


def test_archive_symlinks_are_rejected(tmp_path):
    archive = tmp_path / 'test.zip'
    info = zipfile.ZipInfo('plugin.video.fanfilm/link')
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(archive, 'w') as zipped:
        zipped.writestr(info, '../../escape')
    with pytest.raises(ValueError, match='Unsafe archive member'):
        sync.extract_archive(archive, tmp_path / 'out')


def test_three_way_merge_retains_native_changes_and_local_removals(tmp_path):
    base, latest, local, staged = [tmp_path / name for name in ('base', 'latest', 'local', 'staged')]
    original = b'kodi = True\n# context 1\n# context 2\n# context 3\nprovider = "old"\n'
    name = 'lib/ff/source_utils.py'
    write(base, name, original)
    write(local, name, original.replace(b'True', b'False'))
    write(latest, name, original.replace(b'"old"', b'"new"'))
    removed = 'lib/sources/xx/external.py'
    write(base, removed, b'kodi old\n')
    write(latest, removed, b'kodi new\n')
    custom = write(local, 'lib/sources/en/seadex.py', b'fork-only\n')
    before = {p: p.read_bytes() for p in local.rglob('*') if p.is_file()}
    rows = sync.stage_changes(base, latest, local, staged)
    assert (staged / name).read_bytes() == original.replace(b'True', b'False').replace(b'"old"', b'"new"')
    assert {row['path']: row['status'] for row in rows} == {name: 'merged', removed: 'kept-local-removal'}
    assert not (staged / removed).exists()
    assert custom.read_bytes() == b'fork-only\n'
    assert {p: p.read_bytes() for p in local.rglob('*') if p.is_file()} == before


def test_conflicts_and_retired_local_changes_remain_reviewable(tmp_path):
    base, latest, local, staged = [tmp_path / name for name in ('base', 'latest', 'local', 'staged')]
    conflict = 'lib/sources/en/provider.py'
    write(base, conflict, b'url = "old"\n')
    write(latest, conflict, b'url = "upstream"\n')
    write(local, conflict, b'url = "fork"\n')
    retired = 'lib/sources/en/retired.py'
    write(base, retired, b'old\n')
    write(local, retired, b'custom\n')
    rows = sync.stage_changes(base, latest, local, staged)
    assert {row['path']: row['status'] for row in rows} == {conflict: 'conflict', retired: 'retired-locally-modified'}
    merged = (staged / conflict).read_text()
    assert '<<<<<<< fork' in merged and '||||||| baseline' in merged and '>>>>>>> upstream' in merged
    assert (local / retired).read_bytes() == b'custom\n'


def test_unchanged_provider_move_preserves_fork_edits(tmp_path):
    base, latest, local, staged = [tmp_path / name for name in ('base', 'latest', 'local', 'staged')]
    previous, new = 'lib/sources/xx/provider.py', 'lib/sources/en/provider.py'
    write(base, previous, b'upstream\n')
    write(latest, new, b'upstream\n')
    write(local, previous, b'fork changes\n')
    rows = sync.stage_changes(base, latest, local, staged, {previous: new})
    assert rows == [{'path': new, 'status': 'moved', 'previous_path': previous}]
    assert (staged / new).read_bytes() == b'fork changes\n'
    assert (local / previous).exists()


def test_binary_conflict_keeps_both_versions(tmp_path):
    base, latest, local, staged = [tmp_path / name for name in ('base', 'latest', 'local', 'staged')]
    name = 'icon.png'
    write(base, name, b'\0old')
    write(latest, name, b'\0upstream')
    write(local, name, b'\0fork')
    rows = sync.stage_changes(base, latest, local, staged)
    assert rows[0]['status'] == 'binary-conflict'
    assert (staged / name).read_bytes() == b'\0fork'
    assert (staged / (name + '.upstream')).read_bytes() == b'\0upstream'
