#!/usr/bin/env python3
"""Build validation: install a wheel into a fresh environment and run it offline."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent

HEADLESS_SMOKE = r'''
import asyncio
import sys
import tui.environment
sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
from tui.app import FanFilmApp
from tui.screens.home import HomeScreen
from tui.screens.settings import SettingsScreen
from tui.screens.downloads import DownloadsScreen
from tui.server import CloudflareServer
from tui.discord_rpc import DiscordRPCManager

CloudflareServer.start = lambda self: True
CloudflareServer.stop = lambda self: None
DiscordRPCManager.start = lambda self: None
DiscordRPCManager.shutdown = lambda self: None
FanFilmApp.refresh_provider_tokens = staticmethod(lambda: None)
for name in ('load_genre_map', 'load_trending', 'load_popular', 'load_top_rated', 'fetch_romanized_titles'):
    setattr(HomeScreen, name, lambda *args, **kwargs: None)

class CheckedApp(FanFilmApp):
    def __init__(self):
        super().__init__()
        self.errors = []
    def _handle_exception(self, error):
        self.errors.append(error)
        return super()._handle_exception(error)

async def check():
    app = CheckedApp()
    async with app.run_test(size=(120, 48)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, HomeScreen)
        app.action_goto_settings()
        await pilot.pause()
        assert isinstance(app.screen, SettingsScreen)
        await pilot.press('escape')
        app.action_goto_downloads()
        await pilot.pause()
        assert isinstance(app.screen, DownloadsScreen)
        await pilot.press('escape')
        assert isinstance(app.screen, HomeScreen)
        assert not app.errors, repr(app.errors)
    assert not app.errors, repr(app.errors)
asyncio.run(check())
print('Installed headless UI: home, settings, downloads passed')
'''


def run(command, *, cwd, env, capture=False, timeout=180):
    result = subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=capture, timeout=timeout)
    if result.returncode:
        if capture:
            print(result.stdout, end='')
            print(result.stderr, end='', file=sys.stderr)
        raise RuntimeError(f'Command exited {result.returncode}: {command[0]}')
    return result.stdout


def fingerprint(roots):
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
            for root in roots for path in root.rglob('*')
            if path.is_file() and '__pycache__' not in path.parts}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wheel', type=Path, help='Built wheel (defaults to the latest dist/fanfilm_tui wheel)')
    parser.add_argument('--offline', action='store_true', help='Install only from the populated uv cache')
    args = parser.parse_args(argv)
    wheels = list((ROOT / 'dist').glob('fanfilm_tui-*.whl'))
    if args.wheel is None and not wheels:
        parser.error('Build the wheel first: make package')
    wheel = (args.wheel or max(wheels, key=lambda path: path.stat().st_mtime)).resolve()
    if not shutil.which('uv'):
        parser.error('uv is required to install the locked dependencies')
    with zipfile.ZipFile(wheel) as zipped:
        leaked = [name for name in zipped.namelist()
                  if '__pycache__' in name or name.endswith(('.pyc', '.pyo', '.so', '.log', '.db')) or '.db-' in name]
        if leaked:
            raise RuntimeError(f'Generated files in wheel: {leaked}')

    env = os.environ.copy()
    for name in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV'):
        env.pop(name, None)
    with tempfile.TemporaryDirectory(prefix='fanfilm-wheel-check-') as temporary:
        scratch = Path(temporary)
        empty = scratch / 'empty'
        empty.mkdir()
        environment = scratch / 'venv'
        requirements = scratch / 'requirements.txt'
        run(['uv', 'export', '--frozen', '--no-emit-project', '--no-dev', '--output-file', str(requirements)],
            cwd=ROOT, env=env, capture=True)
        run(['uv', 'venv', '--python', sys.executable, str(environment)], cwd=empty, env=env)
        python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        run(['uv', 'pip', 'install', *(['--offline'] if args.offline else []), '--python', str(python), '--requirement', str(requirements), str(wheel)], cwd=empty, env=env)
        package_paths = json.loads(run([str(python), '-I', '-c',
            'import json,fanfilm_core,fanfilm_resolveurl,tui; print(json.dumps([str(p.__path__[0]) for p in (fanfilm_core,fanfilm_resolveurl,tui)]))'],
            cwd=empty, env=env, capture=True))
        roots = [Path(path).resolve() for path in package_paths]
        if any(not path.is_relative_to(environment) for path in roots):
            raise RuntimeError(f'Packages were loaded outside the fresh environment: {roots}')
        before = fingerprint(roots)
        env['FF_PROFILE_DIR'] = str(scratch / 'profile')
        output = run([str(python), '-I', '-m', 'fanfilm_tui', '--check'], cwd=empty, env=env, capture=True)
        report = json.loads(output)
        if not report['ok']:
            raise RuntimeError(f'Installed diagnostic failed: {report}')
        pins = json.loads((ROOT / 'upstream.json').read_text())
        if report['fanfilm_upstream'] != pins['fanfilm']['version'] or report['resolveurl_upstream'] != pins['resolveurl']['version']:
            raise RuntimeError('Installed upstream versions do not match the recorded pins')
        print(json.dumps(report, indent=2))
        entrypoint = environment / ('Scripts/fanfilm-tui.exe' if os.name == 'nt' else 'bin/fanfilm-tui')
        version = run([str(entrypoint), '--version'], cwd=empty, env=env, capture=True).strip()
        if version != f'fanfilm-tui {report["version"]}':
            raise RuntimeError(f'Console entry point version mismatch: {version}')
        run([str(python), '-I', '-c', HEADLESS_SMOKE], cwd=empty, env=env, timeout=60)
        if fingerprint(roots) != before:
            raise RuntimeError('Startup modified installed package files')
        print('Fresh wheel installation passed; installed resources remained unchanged')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
