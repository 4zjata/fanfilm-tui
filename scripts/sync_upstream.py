#!/usr/bin/env python3
"""Check upstream releases or prepare verified three-way merges for review.

This script writes only to its cache and the requested staging directory.
It never changes the application checkout. See docs/upstream-maintenance.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / 'plugin.video/plugin.video.fanfilm'
SCOPES = ('lib/sources/', 'lib/resolvers/', 'lib/api/', 'lib/ff/',
          'resources/settings.xml', 'resources/language/', 'const.py', 'cdefs.py',
          'addon.xml', 'changelog.txt', 'icon.png', 'fanart.jpg')


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fetch_archive(record, cache):
    """Fetch immutable bytes, then verify before extraction or merge."""
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f'{record["sha256"]}.zip'
    if not path.exists():
        url = (f'https://raw.githubusercontent.com/fanfilm-pl/repository.fanfilm/{record["commit"]}/'
               f'zips/plugin.video.fanfilm/plugin.video.fanfilm-{record["version"]}.zip')
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read(64 * 1024 * 1024 + 1)
        if len(data) > 64 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != record['sha256'].lower():
            raise ValueError('Upstream archive checksum mismatch or size limit exceeded')
        descriptor, temporary = tempfile.mkstemp(dir=cache)
        try:
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(data)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    if sha256(path) != record['sha256'].lower():
        raise ValueError(f'Cached archive checksum mismatch: {path.name}')
    return path


def extract_archive(archive, destination):
    with zipfile.ZipFile(archive) as zipped:
        if sum(item.file_size for item in zipped.infolist()) > 256 * 1024 * 1024:
            raise ValueError('Expanded archive exceeds size limit')
        for item in zipped.infolist():
            path = PurePosixPath(item.filename)
            if (path.is_absolute() or '..' in path.parts or '\\' in item.filename
                    or not path.parts or path.parts[0] != 'plugin.video.fanfilm'
                    or stat.S_ISLNK(item.external_attr >> 16)):
                raise ValueError(f'Unsafe archive member: {item.filename}')
        zipped.extractall(destination)
    return destination / 'plugin.video.fanfilm'


def selected_paths(root):
    return {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()
            and '__pycache__' not in p.parts
            and any(p.relative_to(root).as_posix().startswith(scope) if scope.endswith('/')
                    else p.relative_to(root).as_posix() == scope for scope in SCOPES)}


def stage_changes(baseline, latest, local, destination, moves=None):
    """Merge upstream changes while retaining fork edits and local removals."""
    rows = []
    moves = moves or {}
    reverse_moves = {new: old for old, new in moves.items()}
    paths = selected_paths(baseline) | selected_paths(latest)
    for relative in sorted(paths):
        if relative in moves and (latest / moves[relative]).exists():
            continue
        previous = reverse_moves.get(relative, relative)
        base_path, upstream_path = baseline / previous, latest / relative
        local_path = local / relative
        if not local_path.exists() and previous != relative:
            local_path = local / previous
        moved = previous != relative and local_path == local / previous and local_path.is_file()
        base = base_path.read_bytes() if base_path.is_file() else None
        remote = upstream_path.read_bytes() if upstream_path.is_file() else None
        current = local_path.read_bytes() if local_path.is_file() else None
        if (base == remote or current == remote) and not moved:
            continue
        if remote is None:
            rows.append({'path': relative, 'status': 'retired' if current == base else 'retired-locally-modified'})
            continue
        if current is None and base is not None:
            rows.append({'path': relative, 'status': 'kept-local-removal'})
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        move_details = {'previous_path': previous} if moved else {}
        if moved and (base == remote or current == remote):
            target.write_bytes(current)
            rows.append({'path': relative, 'status': 'moved', **move_details})
            continue
        if current is None or current == base:
            target.write_bytes(remote)
            rows.append({'path': relative, 'status': 'added' if base is None else 'updated', **move_details})
            continue
        if b'\0' in remote or b'\0' in current or (base is not None and b'\0' in base):
            target.write_bytes(current)
            target.with_name(target.name + '.upstream').write_bytes(remote)
            rows.append({'path': relative, 'status': 'binary-conflict', **move_details})
            continue
        with tempfile.TemporaryDirectory() as temporary:
            files = [Path(temporary) / name for name in ('local', 'base', 'upstream')]
            for path, data in zip(files, (current, base or b'', remote)):
                path.write_bytes(data)
            result = subprocess.run(['git', 'merge-file', '--diff3', '--stdout', '-L', 'fork', '-L', 'baseline', '-L', 'upstream', *map(str, files)], capture_output=True)
            if result.returncode not in range(128):
                raise RuntimeError(result.stderr.decode(errors='replace'))
            target.write_bytes(result.stdout)
            rows.append({'path': relative, 'status': 'conflict' if result.returncode else 'merged',
                         'conflicts': result.returncode, **move_details})
    return rows


def stage_resolveurl(checkout, destination, record):
    head = subprocess.check_output(['git', '-C', str(checkout), 'rev-parse', 'HEAD'], text=True).strip()
    if head != record['commit']:
        raise ValueError('ResolveURL checkout does not match the pinned commit')
    if subprocess.check_output(['git', '-C', str(checkout), 'status', '--porcelain', '--', 'script.module.resolveurl'], text=True).strip():
        raise ValueError('ResolveURL checkout has uncommitted changes')
    addon = checkout / 'script.module.resolveurl'
    if ET.parse(addon / 'addon.xml').getroot().get('version') != record['version']:
        raise ValueError('ResolveURL addon version does not match the pin')
    shutil.copytree(addon, destination / 'resolveurl-upstream', ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.so'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--check', action='store_true', help='Compare current release metadata with the recorded version')
    modes.add_argument('--prepare', type=Path, metavar='DIR', help='Prepare merges in an empty staging directory')
    parser.add_argument('--upstream-dir', type=Path, help='Local distribution checkout for --check')
    parser.add_argument('--resolveurl-dir', type=Path, help='Pinned ResolveURL checkout to include in staging')
    parser.add_argument('--cache', type=Path, default=ROOT / '.upstream-cache')
    args = parser.parse_args(argv)
    pins = json.loads((ROOT / 'upstream.json').read_text())
    if args.check:
        if args.upstream_dir:
            metadata = (args.upstream_dir / 'zips/addons.xml').read_bytes()
        else:
            with urllib.request.urlopen('https://raw.githubusercontent.com/fanfilm-pl/repository.fanfilm/main/zips/addons.xml', timeout=30) as response:
                metadata = response.read(4 * 1024 * 1024)
        version = next(node.get('version') for node in ET.fromstring(metadata).iter('addon') if node.get('id') == 'plugin.video.fanfilm')
        print(json.dumps({'recorded': pins['fanfilm']['version'], 'available': version,
                          'current': version == pins['fanfilm']['version']}))
        return 0 if version == pins['fanfilm']['version'] else 2
    if args.prepare.exists() and any(args.prepare.iterdir()):
        parser.error('Staging directory must be empty')
    args.prepare.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='fanfilm-upstream-') as temporary:
        temporary = Path(temporary)
        baseline = extract_archive(fetch_archive(pins['baseline'], args.cache), temporary / 'baseline')
        latest = extract_archive(fetch_archive(pins['fanfilm'], args.cache), temporary / 'latest')
        rows = stage_changes(baseline, latest, ADDON, args.prepare / 'fanfilm', pins['moves'])
    if args.resolveurl_dir:
        stage_resolveurl(args.resolveurl_dir, args.prepare, pins['resolveurl'])
    (args.prepare / 'manifest.json').write_text(json.dumps({'pins': pins, 'changes': rows}, indent=2) + '\n')
    print(f'Prepared {len(rows)} changes in {args.prepare}; review manifest.json and resolve every conflict before copying files.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
