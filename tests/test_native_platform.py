"""Regres naprawionych luk dawnych mocków Kodi (lib/native)."""
import xbmc
import xbmcgui
import xbmcvfs


def test_window_properties_are_process_global():
    """Kodi: Window(10000) to trwały worek — mock gubił dane między uchwytami."""
    w1 = xbmcgui.Window(10000)
    w1.setProperty('ff.test.key', 'value1')
    w2 = xbmcgui.Window(10000)
    assert w2.getProperty('ff.test.key') == 'value1'
    w2.clearProperty('ff.test.key')
    assert w1.getProperty('ff.test.key') == ''


def test_anonymous_windows_stay_isolated():
    w1 = xbmcgui.Window()
    w1.setProperty('k', 'v')
    assert xbmcgui.Window().getProperty('k') == ''


def test_stat_returns_real_size(tmp_path):
    """Mock zwracał st_size=0 — psuł resume pobierania."""
    f = tmp_path / 'x.bin'
    f.write_bytes(b'12345')
    assert xbmcvfs.Stat(str(f)).st_size() == 5


def test_vfs_real_operations(tmp_path):
    src = tmp_path / 'a.txt'
    src.write_text('data')
    dst = tmp_path / 'b.txt'
    assert xbmcvfs.copy(str(src), str(dst))
    assert dst.read_text() == 'data'
    assert xbmcvfs.rename(str(dst), str(tmp_path / 'c.txt'))
    assert xbmcvfs.delete(str(tmp_path / 'c.txt'))
    assert not (tmp_path / 'c.txt').exists()


def test_supported_media_not_empty():
    """Mock zwracał '' — source_utils dzielił to na ['']."""
    media = xbmc.getSupportedMedia('video')
    assert '.mkv' in media and '.mp4' in media


def test_settings_typed_setters_persist():
    """W mocku setBool/setInt były no-op `pass`."""
    from lib.ff.settings import settings
    key = 'tui.advanced_mode'
    original = settings.getBool(key)
    try:
        settings.setBool(key, not original)
        assert settings.getBool(key) == (not original)
    finally:
        settings.setBool(key, original)


def test_dialog_autoconfirms_without_handler():
    d = xbmcgui.Dialog()
    assert d.yesno('t', 'm') is True
    assert d.ok('t', 'm') is True
    assert d.yesnocustom('t', 'm') == 2
