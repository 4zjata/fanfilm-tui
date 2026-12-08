"""Natywny VFS: realne operacje na plikach + resolver `special://`.

Zastępuje `lib/fake/xbmcvfs.py`. Różnice względem mocka:
- `Stat` zwraca PRAWDZIWE wartości (mock zwracał 0, psując resume pobierania),
- `copy`/`delete`/`rename`/`rmdir` naprawdę działają (mock: no-op `True`).
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import List, Tuple, Union


class File:
    """Uchwyt pliku zgodny z xbmcvfs.File."""

    def __init__(self, filepath: str, mode: str = 'r') -> None:
        self._path = Path(filepath)
        self._mode = mode
        # If mode allows writing, ensure directory exists
        if any(m in mode for m in 'wax'):
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self._path, self._mode)

    def __enter__(self) -> 'File':
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def read(self, numBytes: int = -1) -> str:
        return self._file.read(numBytes)

    def readBytes(self, numBytes: int = -1) -> bytearray:
        return bytearray(self._file.read(numBytes))

    def write(self, buffer: Union[str, bytes, bytearray]) -> bool:
        return self._file.write(buffer) > 0

    def size(self) -> int:
        return self._path.stat().st_size

    def seek(self, seekBytes: int, iWhence: int = 0) -> None:
        self._file.seek(seekBytes, iWhence)

    def tell(self) -> int:
        return self._file.tell()

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None


class Stat:
    """Realny stat (mock zwracał same zera — psuł logikę rozmiaru/resume)."""

    def __init__(self, path: str) -> None:
        try:
            self._st = os.stat(path)
        except OSError:
            self._st = None

    def _get(self, attr: str) -> int:
        return int(getattr(self._st, attr, 0)) if self._st else 0

    def st_mode(self) -> int:
        return self._get('st_mode')

    def st_ino(self) -> int:
        return self._get('st_ino')

    def st_dev(self) -> int:
        return self._get('st_dev')

    def st_nlink(self) -> int:
        return self._get('st_nlink')

    def st_uid(self) -> int:
        return self._get('st_uid')

    def st_gid(self) -> int:
        return self._get('st_gid')

    def st_size(self) -> int:
        return self._get('st_size')

    def st_atime(self) -> int:
        return self._get('st_atime')

    def st_mtime(self) -> int:
        return self._get('st_mtime')

    def st_ctime(self) -> int:
        return self._get('st_ctime')


def copy(strSource: str, strDestination: str) -> bool:
    try:
        shutil.copy2(strSource, strDestination)
        return True
    except OSError:
        return False


def delete(file: str) -> bool:
    try:
        os.remove(file)
        return True
    except OSError:
        return False


def rename(file: str, newFile: str) -> bool:
    try:
        os.replace(file, newFile)
        return True
    except OSError:
        return False


def exists(path: str) -> bool:
    return Path(path).exists()


def makeLegalFilename(filename: str) -> str:
    def legal(fname: str) -> str:  # see: CUtil::MakeLegalFileName
        if WINDOWS:
            fname = re.sub(r'[/\\?:*"<>|]', '_', fname)
        else:
            fname = re.sub('[/\\?]', '_', fname)
        if fname.endswith('. '):
            fname = fname[:-2]
        return fname

    # see: CUtil::MakeLegalPath
    import platform
    WINDOWS = platform.system() == 'Windows'
    scheme, sep, path = filename.rpartition('://')
    if sep and scheme not in ('file', 'win-lib', 'smb', 'nfs'):
        return filename
    if trailing_slash := filename.endswith('/'):
        filename = filename[:-1]
    if sep and not path.startswith('/'):
        path = f'/{path}'
    if WINDOWS:
        parts = re.split(r'[\\/]', path)
    else:
        parts = path.split('/')
    filename = '/'.join(parts[:1] + [legal(p) for p in parts[1:]])
    if trailing_slash:
        filename += '/'
    return filename


def translatePath(path: str) -> str:
    # see: https://kodi.wiki/view/Special_protocol
    from lib.fake.fake_api import KODI_PATH
    if path == 'special://xbmc/system/certs/cacert.pem':
        import certifi
        return certifi.where()
    mappings = {'userdata': KODI_PATH / 'userdata', 'profile': KODI_PATH / 'userdata',
                'masterprofile': KODI_PATH / 'userdata', 'database': KODI_PATH / 'userdata/Database',
                'home': KODI_PATH, 'temp': KODI_PATH / 'temp', 'logpath': KODI_PATH / 'temp'}
    if path.startswith('special://'):
        name, _, suffix = path[len('special://'):].partition('/')
        if name in mappings:
            target = (mappings[name] / suffix).resolve()
            if not target.is_relative_to(mappings[name].resolve()):
                raise ValueError('Path escapes special directory')
            return str(target)

    return str(path)


def validatePath(path: str) -> str:
    return str(Path(path).absolute())


def mkdir(path: str) -> bool:
    p = Path(path)
    p.mkdir(exist_ok=True)
    return p.is_dir()


def mkdirs(path: str) -> bool:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p.is_dir()


def rmdir(path: str, force: bool = False) -> bool:
    try:
        if force:
            shutil.rmtree(path)
        else:
            os.rmdir(path)
        return True
    except OSError:
        return False


def listdir(path: str) -> Tuple[List[str], List[str]]:
    try:
        return next(os.walk(path))[1:]
    except StopIteration:
        return ([], [])
