"""Health sampling must use the providers requested for the scrape."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace


def test_force_all_is_kept_during_resolution_and_restored_afterwards(monkeypatch):
    path = Path(__file__).resolve().parent.parent / 'scripts/provider_health.py'
    spec = importlib.util.spec_from_file_location('provider_health_offline', path)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    item = object()
    candidate = SimpleNamespace(provider='fork-provider', ffitem=item)

    class Sources:
        SKIP_SOURCE_CACHE = False
        FORCE_ALL_PROVIDERS = False
        DEBUG_SINGLE_PROVIDER = None

        def __init__(self):
            self.sources = [candidate]
            self.provider_reports = {'fork-provider': object()}

        def getConstants(self, **kwargs):
            assert self.FORCE_ALL_PROVIDERS, 'Disabled provider was removed before resolution'

        def get_sources(self, **kwargs):
            pass

        def resolve_source(self, source):
            return 'magnet:?xt=urn:btih:' + 'a' * 40

    monkeypatch.setattr(harness, 'sources', Sources)
    monkeypatch.setattr(harness, '_make_item', lambda kind: ('title', item))
    monkeypatch.setattr(harness, '_build_query', lambda item: {})
    _, reports, resolved = harness.run_title('anime', timeout=1, resolve_n=1, force_all=True, only=None)
    assert reports and resolved == {'fork-provider': (1, 1)}
    assert (Sources.SKIP_SOURCE_CACHE, Sources.FORCE_ALL_PROVIDERS, Sources.DEBUG_SINGLE_PROVIDER) == (False, False, None)
