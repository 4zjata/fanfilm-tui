"""Konteksty addonów i magazyn ustawień (zastępuje `lib/fake/xbmcaddon.py`).

Różnice względem mocka:
- typowane settery (`setBool`/`setInt`/`setNumber`/`set*List`) NAPRAWDĘ zapisują
  (w mocku były no-op `pass` — bool/int nigdy nie trafiały do settings.xml),
- zapis na dysk następuje od razu po zmianie (debounce przez `_dirty`),
  z zachowaniem backupu i zapisu awaryjnego w `atexit`.

Wspiera wiele kontekstów addonów (`Addon('script.module.resolveurl')` ma
własne settings.xml/addon.xml) — wymagane przez resolveurl.
"""
from __future__ import annotations

import atexit as _atexit
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import ClassVar, Dict, List, Optional, TYPE_CHECKING

try:
    from lxml import etree as _etree

    def _xpath(elem: '_Element', _path: str, **kwargs):
        return elem.xpath(_path, **kwargs)
except ImportError:
    from xml.etree import ElementTree as _etree

    def _xpath(elem: '_Element', _path: str, **kwargs):
        return elem.findall(_path, **kwargs)

from lib.fake.fake_tools import DeprecatedError, deprecated_warning
from lib.fake import fake_api

if TYPE_CHECKING:
    from lxml.etree import _Element, _ElementTree

_save_lock = threading.RLock()


@_atexit.register
def _save_settings_at_exit():
    """Zapis awaryjny wszystkich zmienionych ustawień przy wyjściu."""
    for addon in Addon._instances.values():
        if (sets := addon._settings) is not None:
            sets.save()


class Addon:

    LANG: ClassVar[str] = 'pl-PL'
    _instances: ClassVar[Dict[str, 'Addon']] = {}
    _current: ClassVar[Optional['Addon']] = None

    def __new__(cls, id: Optional[str] = None) -> 'Addon':
        try:
            return cls._instances[id or '']
        except KeyError:
            pass
        obj = object.__new__(cls)
        return obj

    def __init__(self, id: Optional[str] = None) -> None:
        if getattr(self, '_initialized', False):
            return
        self._initialized = True
        self._id: str = id or ''
        self._lang: str = fake_api.LOCALE
        self._settings: Optional[Settings] = None
        self._xml_root: '_Element' = None  # 'addon.xml'
        self._translation: Optional[Dict[int, str]] = None
        self.__class__._instances[self._id] = self
        if not self._id:
            self._id = self.xml_root.attrib.get('id', 'plugin.video.fanfilm')
            self.__class__._instances[self._id] = self
            self.__class__._current = self

    @property
    def path(self) -> Path:
        if self._id and self is not self._current:
            path = Path(__file__).parent.parent.parent.parent / self._id
            if path.exists():
                return path
            if self._id == 'script.module.resolveurl':
                from importlib.resources import files
                try:
                    return Path(str(files('fanfilm_resolveurl')))
                except ModuleNotFoundError:
                    pass
            return fake_api.KODI_PATH / 'addons' / self._id
        return Path(__file__).parent.parent.parent

    @property
    def xml_root(self) -> '_Element':
        if self._xml_root is None:
            try:
                tree: '_ElementTree' = _etree.parse(str(self.path / 'addon.xml'))
                self._xml_root = tree.getroot()
            except OSError:
                self._xml_root = _etree.Element('addon')
        return self._xml_root

    @property
    def translation(self) -> Dict[int, str]:
        if self._translation is None:
            self._translation = {}
            rx_id = re.compile(r'msgctxt\s+"#(\d+)"')
            rx_en = re.compile(r'msgid\s+"(.*)"')
            rx_tr = re.compile(r'msgstr\s+"(.*)"')
            if self._id.startswith('resource.language.') and (path := self.path / 'resources' / 'strings.po').exists():
                pass
            else:
                for lang in (self._lang, 'en_GB', 'en_US'):
                    path = self.path / 'resources' / 'language' / f'resource.language.{lang.lower().replace("-", "_")}' / 'strings.po'
                    if path.exists():
                        break
                else:
                    return {}
            with open(path, encoding='utf-8') as f:
                mid, src = None, ''
                for ln in f:
                    ln = ln.rstrip()
                    if (m := rx_id.fullmatch(ln)):
                        mid = int(m[1])
                    elif (m := rx_en.fullmatch(ln)):
                        src = m[1]
                    elif (m := rx_tr.fullmatch(ln)):
                        if mid:
                            self._translation[mid] = m[1] or src
                        mid, src = None, ''
                    else:
                        mid, src = None, ''
        return self._translation

    def getLocalizedString(self, id: int) -> str:
        return self.translation.get(id, f'#{id}')

    def getSettings(self) -> 'Settings':
        if self._settings is None:
            path = Path(self.getAddonInfo('profile')) / 'settings.xml'
            if not path.exists():
                Settings._create(path, source_addon_path=self.path)
            self._settings = Settings(path, addon_path=self.path)
        return self._settings

    def getSetting(self, id: str) -> str:
        return self.getSettings().getString(id)

    def getSettingBool(self, id: str) -> bool:
        raise DeprecatedError()

    def getSettingInt(self, id: str) -> int:
        raise DeprecatedError()

    def getSettingNumber(self, id: str) -> float:
        raise DeprecatedError()

    def getSettingString(self, id: str) -> str:
        raise DeprecatedError()

    def setSetting(self, id: str, value: str) -> None:
        deprecated_warning()
        self.setSettingString(id, value)

    def setSettingBool(self, id: str, value: bool) -> bool:
        deprecated_warning()
        self.getSettings().setBool(id, value)
        return True

    def setSettingInt(self, id: str, value: int) -> bool:
        deprecated_warning()
        self.getSettings().setInt(id, value)
        return True

    def setSettingNumber(self, id: str, value: float) -> bool:
        deprecated_warning()
        self.getSettings().setNumber(id, value)
        return True

    def setSettingString(self, id: str, value: str) -> bool:
        deprecated_warning()
        self.getSettings().setString(id, value)
        return True

    def openSettings(self) -> None:
        pass

    def getAddonInfo(self, id: str) -> str:
        id = id.lower()
        if id == 'id':
            return self._id
        if id == 'path':
            return str(self.path)
        if id == 'name':
            return self.xml_root.attrib.get('name', self._id)
        if id == 'version':
            return self.xml_root.attrib.get('version', "999")
        if id == 'profile':
            return str(fake_api.KODI_PATH / f'userdata/addon_data/{self._id}/')
        if id == 'author':
            return self.xml_root.attrib.get('provider-name', '')
        if id == 'changelog':
            meta = _xpath(self.xml_root, './extension[@point="xbmc.addon.metadata"]/news')
            return meta[0].text if meta else ''
        if id == 'description':
            meta = None
            lang = self._lang.partition('_')[0].lower()
            if lang:
                meta = _xpath(self.xml_root, f'./extension[@point="xbmc.addon.metadata"]/description[@lang="{lang}"]')
            if not meta:
                meta = _xpath(self.xml_root, './extension[@point="xbmc.addon.metadata"]/description')
            return meta[0].text if meta else ''
        if id in ('fanart', 'icon'):
            meta = _xpath(self.xml_root, f'./extension[@point="xbmc.addon.metadata"]/assets/{id}')
            if meta:
                return str(self.path / meta[0].text)
            return ''
        return ''


class Settings:
    """Typowany magazyn ustawień persystowany do `<profile>/settings.xml`."""

    API_LANGUAGE: ClassVar[Optional[str]] = None

    def __init__(self, path: Optional[Path] = None, addon_path: Optional[Path] = None) -> None:
        self._path: Optional[Path] = path
        self._tree: Optional['_ElementTree'] = None
        self._root: Optional['_Element'] = None
        if self._path and self._path.exists():
            self._tree = _etree.parse(str(path))
            self._root = self._tree.getroot()

        self._setting_defs = None
        if addon_path:
            settings_xml_path = addon_path / 'resources' / 'settings.xml'
            if settings_xml_path.exists():
                try:
                    self._setting_defs = _etree.parse(str(settings_xml_path)).getroot()
                except Exception:
                    pass
        if self._setting_defs is None:
            try:
                self._setting_defs = _etree.parse(str(Path(__file__).parent.parent.parent / 'resources' / 'settings.xml')).getroot()
            except Exception:
                pass

        self._types = {}
        self._defaults = {}
        if self._setting_defs is not None:
            for s in _xpath(self._setting_defs, './/setting'):
                sid = s.attrib.get('id')
                if sid:
                    self._types[sid] = s.attrib.get('type', 'string')
                    # Kodi v2 settings use a <default> child element; fall back to attribute
                    default_el = s.find('default')
                    if default_el is not None and default_el.text is not None:
                        self._defaults[sid] = default_el.text
                    else:
                        self._defaults[sid] = s.attrib.get('default', '')
        self._dirty: bool = False

    # --- gettery ---

    def getBool(self, id: str) -> bool:
        return self.getString(id).lower() in ('true', '1')

    def getInt(self, id: str) -> int:
        val = self.getString(id)
        try:
            return int(val)
        except ValueError:
            try:
                return int(self._defaults.get(id, ''))
            except ValueError:
                return 0

    def getNumber(self, id: str) -> float:
        val = self.getString(id)
        try:
            return float(val)
        except ValueError:
            try:
                return float(self._defaults.get(id, ''))
            except ValueError:
                return 0.0

    def getString(self, id: str) -> str:
        if (value := fake_api.SETTINGS.get(id)) is not None:
            return value
        if self.API_LANGUAGE is not None and id == 'api.language':
            return self.API_LANGUAGE
        if self._root is not None:
            try:
                value = _xpath(self._root, f'./setting[@id="{id}"]')[0].text
                # Older native profiles wrote blank values for Kodi v1 defaults.
                # An empty numeric/bool value cannot represent an explicit choice.
                if value is None and self._types.get(id) in ('bool', 'boolean', 'number', 'integer', 'slider'):
                    return self._defaults.get(id, '')
                return value or ''
            except IndexError:
                pass
        if id in self._defaults:
            return self._defaults[id]
        return ''

    def getBoolList(self, id: str) -> List[bool]:
        return [v.lower() in ('true', '1') for v in self.getStringList(id)]

    def getIntList(self, id: str) -> List[int]:
        return [int(v) for v in self.getStringList(id) if v.lstrip('-').isdigit()]

    def getNumberList(self, id: str) -> List[float]:
        out: List[float] = []
        for v in self.getStringList(id):
            try:
                out.append(float(v))
            except ValueError:
                pass
        return out

    def getStringList(self, id: str) -> List[str]:
        raw = self.getString(id)
        return raw.split('|') if raw else []

    # --- settery (w mocku były no-op — tu realnie zapisują) ---

    def setBool(self, id: str, value: bool) -> None:
        self.setString(id, 'true' if value else 'false')

    def setInt(self, id: str, value: int) -> None:
        self.setString(id, str(int(value)))

    def setNumber(self, id: str, value: float) -> None:
        self.setString(id, str(value))

    def setString(self, id: str, value: str) -> None:
        value = str(value)
        with _save_lock:
            previous_override = fake_api.SETTINGS.get(id)
            fake_api.SETTINGS[id] = value
            if fake_api.SETTINGS_READONLY:
                return
            if self._tree is None or self._root is None:
                return
            node = next((n for n in self._root if n.get('id') == id), None)
            created = node is None
            if created:
                node = _etree.SubElement(self._root, 'setting', id=id)
            if node.text == value:
                return
            old_text, old_attributes, old_dirty = node.text, dict(node.attrib), self._dirty
            self._dirty = True
            node.text = value
            node.attrib.pop('default', None)
            try:
                self.save()
            except OSError:
                if created:
                    self._root.remove(node)
                else:
                    node.text = old_text
                    node.attrib.clear()
                    node.attrib.update(old_attributes)
                self._dirty = old_dirty
                if previous_override is None:
                    fake_api.SETTINGS.pop(id, None)
                else:
                    fake_api.SETTINGS[id] = previous_override
                raise

    def setBoolList(self, id: str, values: List[bool]) -> None:
        self.setStringList(id, ['true' if v else 'false' for v in values])

    def setIntList(self, id: str, values: List[int]) -> None:
        self.setStringList(id, [str(int(v)) for v in values])

    def setNumberList(self, id: str, values: List[float]) -> None:
        self.setStringList(id, [str(v) for v in values])

    def setStringList(self, id: str, values: List[str]) -> None:
        self.setString(id, '|'.join(values))

    # --- persystencja ---

    @staticmethod
    def _sync_file(file_obj) -> None:
        try:
            os.fsync(file_obj.fileno())
        except (OSError, AttributeError):
            pass

    def save(self) -> None:
        """Zapisz na dysk, jeśli są zmiany (natychmiastowa persystencja)."""
        if not self._dirty or fake_api.SETTINGS_READONLY:
            return
        if self._tree is None or self._path is None:
            return
        with _save_lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(prefix='.settings-', dir=self._path.parent)
            os.close(fd)
            try:
                try:
                    self._tree.write(temporary, pretty_print=True)
                except TypeError:
                    self._tree.write(temporary)
                with open(temporary, 'rb') as f:
                    self._sync_file(f)
                if self._path.exists():
                    backup_fd, backup = tempfile.mkstemp(prefix='.settings-backup-', dir=self._path.parent)
                    os.close(backup_fd)
                    try:
                        shutil.copyfile(self._path, backup)
                        os.replace(backup, self._path.with_suffix('.xml.bak'))
                    finally:
                        if os.path.exists(backup):
                            os.unlink(backup)
                os.replace(temporary, self._path)
                self._dirty = False
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)

    @staticmethod
    def _create(path: Path, *, source: Optional[Path] = None, source_addon_path: Optional[Path] = None) -> None:
        if source is None:
            if source_addon_path is not None:
                source = source_addon_path / 'resources' / 'settings.xml'
            if source is None or not source.exists():
                source = Path(__file__).parent.parent.parent / 'resources' / 'settings.xml'
        if not source.exists():
            # addon bez definicji ustawień (np. brak resources/settings.xml)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'<settings version="2"/>')
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tree = _etree.parse(str(source))
        root: '_Element' = tree.getroot()
        out = _etree.Element('settings', version='2')
        for node in root.iterfind('.//setting'):
            if 'id' not in node.attrib:
                continue
            default = node.find('./default')
            default_value = default.text if default is not None else node.attrib.get('default', '')
            if fake_api.SETTINGS_READONLY:
                fake_api.SETTINGS.setdefault(node.attrib['id'], default_value or '')
            else:
                sub = _etree.SubElement(out, 'setting', id=node.attrib['id'])
                if (preset := fake_api.SETTINGS.get(node.attrib['id'])) is not None:
                    sub.text = preset
                else:
                    sub.text = default_value
        if not fake_api.SETTINGS_READONLY:
            fd, temporary = tempfile.mkstemp(prefix='.settings-', dir=path.parent)
            os.close(fd)
            try:
                try:
                    data = _etree.tostring(out, pretty_print=True)
                except TypeError:
                    data = _etree.tostring(out)
                with open(temporary, 'wb') as f:
                    f.write(data)
                    f.flush()
                    Settings._sync_file(f)
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
