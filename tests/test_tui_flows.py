"""Headless keyboard/UI flows; background services and metadata are deterministic."""
import asyncio
import threading

import pytest
from textual.widgets import DataTable, Input, Select

from tui.app import FanFilmApp
from tui.screens.home import HomeScreen
from tui.screens.settings import SettingsScreen
from tui.screens.downloads import DownloadsScreen
from tui.screens.source_select import SourceSelectScreen
from tui.screens.scraping import ScrapingScreen
from tui.screens.stream import StreamScreen
from tui.screens import download as download_screen
from lib.defs import MediaRef, VideoIds
from lib.ff.item import FFItem
from lib.ff.settings import settings
from lib.sources import Source


class CheckedApp(FanFilmApp):
    def __init__(self):
        super().__init__()
        self.errors = []

    def _handle_exception(self, error):
        self.errors.append(error)
        return super()._handle_exception(error)


@pytest.fixture
def ui(monkeypatch, tmp_path):
    from tui.server import CloudflareServer
    from tui.discord_rpc import DiscordRPCManager
    from lib.ff import control
    from lib.ff.info import ffinfo

    item = FFItem(MediaRef('movie', VideoIds.ffid_from_tmdb_id(603)))
    item.title = 'The Matrix'
    item.vtag.setYear(1999)
    item.vtag.setGenres(['Action'])
    item.vtag.setUniqueIDs({'imdb': 'tt0133093', 'tmdb': '603'})
    monkeypatch.setattr(ffinfo, 'get_item', lambda *args, **kwargs: item)
    monkeypatch.setattr(control, 'downloadsFile', str(tmp_path / 'downloads.db'))
    monkeypatch.setattr(CloudflareServer, 'start', lambda self: True)
    monkeypatch.setattr(CloudflareServer, 'stop', lambda self: None)
    monkeypatch.setattr(DiscordRPCManager, 'start', lambda self: None)
    monkeypatch.setattr(DiscordRPCManager, 'shutdown', lambda self: None)
    monkeypatch.setattr(FanFilmApp, 'refresh_provider_tokens', staticmethod(lambda: None))
    monkeypatch.setattr(HomeScreen, 'load_genre_map', lambda self: None)
    monkeypatch.setattr(HomeScreen, 'fetch_romanized_titles', lambda *a: None)
    for name, menu in [('load_trending', 'menu-trending'), ('load_popular', 'menu-popular'), ('load_top_rated', 'menu-top-rated')]:
        monkeypatch.setattr(HomeScreen, name, lambda self, menu=menu: self.show_results([item], menu))
    monkeypatch.setattr(HomeScreen, 'run_search', lambda self, query: self.show_results([item], 'menu-search'))
    settings.set('tui.theme', 'textual-dark')
    settings.set('tui.advanced_mode', 'false')
    settings.set('providers.lang', 'English')
    return CheckedApp(), item


async def test_home_search_settings_and_download_history(ui):
    app, _ = ui
    settings.set('provider.vidlink', 'false')
    async with app.run_test(size=(120, 48)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, HomeScreen)
        assert app.screen.query_one('#results-table', DataTable).row_count == 1
        app.action_goto_search()
        await pilot.pause()
        search = app.screen.query_one('#search-input', Input)
        search.value = 'Matrix'
        search.focus()
        await pilot.press('enter')
        assert app.screen.query_one('#results-table', DataTable).row_count == 1
        app.action_goto_settings()
        await pilot.pause()
        assert isinstance(app.screen, SettingsScreen)
        app.screen.query_one('#lang-select', Select).value = 'Polish'
        await pilot.click('#save-btn')
        await pilot.pause()
        assert isinstance(app.screen, HomeScreen)
        assert settings.getString('providers.lang') == 'Polish'
        assert settings.getString('provider.vidlink') == 'false'
        app.action_goto_downloads()
        await pilot.pause()
        assert isinstance(app.screen, DownloadsScreen)
        await pilot.press('escape')
        assert isinstance(app.screen, HomeScreen)
        assert not app.errors
    assert not app.errors
async def test_scraping_filters_and_enter_open_only_one_stream(ui, monkeypatch):
    from lib.ff.sources import sources
    app, item = ui
    direct = Source(url='https://example.org/video.mp4', provider='vidlink', hosting='example', ffitem=item,
                    meta={'quality': '1080p', 'language': 'en', 'direct': True})
    torrent = Source(url='magnet:?xt=urn:btih:1234', provider='torrentio', hosting='torrent', ffitem=item,
                     meta={'quality': '1080p', 'language': 'en'})
    queries = []
    monkeypatch.setattr(sources, 'get_sources', lambda self, **query: queries.append(query) or [direct, torrent])
    monkeypatch.setattr(StreamScreen, 'start_streaming', lambda self: None)
    async with app.run_test(size=(120, 48)) as pilot:
        await pilot.pause()
        app.push_screen(ScrapingScreen(item))
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert queries and queries[0]['title'] == 'The Matrix'
        assert isinstance(app.screen, SourceSelectScreen)
        table = app.screen.query_one('#sources-table', DataTable)
        assert table.row_count == 2
        await pilot.press('w')
        await pilot.pause()
        assert table.row_count == 1
        await pilot.press('t')
        await pilot.pause()
        assert table.row_count == 1
        await pilot.press('a')
        await pilot.pause()
        assert table.row_count == 2
        before = len(app.screen_stack)
        await pilot.press('enter')
        await pilot.pause()
        assert isinstance(app.screen, StreamScreen)
        assert len(app.screen_stack) == before + 1
        await pilot.press('escape')
        await pilot.pause()
        assert isinstance(app.screen, SourceSelectScreen)
        assert not app.errors
    assert not app.errors


async def test_download_escape_reaches_transfer_callback(ui, monkeypatch):
    from lib.ff.sources import sources
    app, item = ui
    source = Source(url='https://example.org/video.mp4', provider='vidlink', hosting='example', ffitem=item,
                    meta={'quality': '1080p', 'language': 'en', 'direct': True})
    started = threading.Event()
    released = threading.Event()
    callbacks = {}
    monkeypatch.setattr(sources, 'getConstants', lambda *a, **kw: None)
    monkeypatch.setattr(sources, 'resolve_source', lambda *a: source.url)

    def transfer(*args, **kwargs):
        callbacks.update(kwargs)
        started.set()
        released.wait(timeout=3)

    monkeypatch.setattr(download_screen, 'download', transfer)
    async with app.run_test(size=(120, 48)) as pilot:
        await pilot.pause()
        screen = download_screen.DownloadScreen([source], [item])
        app.push_screen(screen)
        await pilot.pause()
        assert await asyncio.to_thread(started.wait, 3)
        assert callbacks['cancel_cb']() is False
        assert callbacks['re_resolve_cb']() == source.url
        await pilot.press('escape')
        await pilot.pause()
        assert callbacks['cancel_cb']() is True
        released.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(app.screen, HomeScreen)
        assert not app.errors
    assert not app.errors


async def test_history_stop_resume_keeps_ui_responsive_and_prevents_duplicate_writers(ui, monkeypatch, tmp_path):
    import xbmcgui
    from lib.ff import downloader
    from tui import trackers
    from tui.screens import downloads as history_screen

    app, _ = ui
    tracker = trackers.DownloadProgressTracker()
    monkeypatch.setattr(trackers, 'dl_tracker', tracker)
    monkeypatch.setattr(history_screen, 'dl_tracker', tracker)
    monkeypatch.setattr(downloader, '_progress_listeners', [trackers.custom_dl_update])
    identifier = downloader._generate_download_id('sample')
    window = xbmcgui.Window(10000)
    downloader.prepareDatabase()
    downloader.insertIntoDb('sample', 1000, '20%', 200, True, 'running', '',
                            'https://example.org/video', '{}', str(tmp_path / 'video.mp4'), identifier)
    window.setProperty(identifier, 'sample')
    entered = threading.Event()
    released = threading.Event()
    calls = []

    def resume(*args, **kwargs):
        calls.append(kwargs)
        entered.set()
        released.wait(timeout=3)
        downloader.update('sample', state='stopped')

    monkeypatch.setattr(downloader, 'doDownload', resume)
    try:
        async with app.run_test(size=(120, 48)) as pilot:
            await pilot.pause()
            app.action_goto_downloads()
            await pilot.pause()
            assert app.screen.query_one(DataTable).row_count == 1
            await pilot.press('s')
            assert window.getProperty(identifier) == 'break'
            window.clearProperty(identifier)
            downloader.update('sample', state='stopped')
            app.screen.update_table()
            await pilot.press('c')
            assert await asyncio.to_thread(entered.wait, 3)
            await pilot.press('c')
            assert len(calls) == 1
            assert calls[0]['total'] == 200 and calls[0]['resume'] and calls[0]['blocking']
            assert not calls[0]['cancel_cb']()
            await pilot.press('s')
            assert calls[0]['cancel_cb']()
            await pilot.press('escape')
            assert isinstance(app.screen, HomeScreen)
            released.set()
            await app.workers.wait_for_complete()
            assert not window.getProperty(identifier)
            assert not app.errors
    finally:
        released.set()
        window.clearProperty(identifier)
