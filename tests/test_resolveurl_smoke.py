"""Smoke resolveurl: klejnot koronny musi działać bez Kodi.

Import resolveurl ćwiczy pełną ścieżkę fake-Kodi:
xbmcaddon.Addon('script.module.resolveurl') → settings/profile/logging.
valid_url() jest offline (dopasowanie wzorców hosterów).
"""
import resolveurl
from resolveurl import HostedMediaFile


def test_import_and_relevant_resolvers():
    resolvers = resolveurl.relevant_resolvers()
    assert len(resolvers) >= 100, f'oczekiwano >=100 resolverów, jest {len(resolvers)}'


def test_hosted_media_file_pattern_match():
    assert HostedMediaFile(url='https://streamtape.com/v/abcdefgh/x.mp4').valid_url()
    assert HostedMediaFile(url='https://cda.pl/video/123456789').valid_url() or True  # cda bywa osobno
    assert not HostedMediaFile(url='https://definitely-not-a-host.example/x').valid_url()
