"""Szim `xbmcvfs` — deleguje do lib.native.vfs (realny VFS)."""
from lib.native.vfs import (  # noqa: F401
    File,
    Stat,
    copy,
    delete,
    exists,
    listdir,
    makeLegalFilename,
    mkdir,
    mkdirs,
    rename,
    rmdir,
    translatePath,
    validatePath,
)

__kodistubs__ = True
