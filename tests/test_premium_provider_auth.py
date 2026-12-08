"""Account providers must stop cleanly when authentication is unavailable."""
import pytest

from lib.sources.pl import rapideo_nopremium_twojlimit as premium


@pytest.mark.parametrize('provider', [premium.NoPremium, premium.Rapideo, premium.TwojLimit])
@pytest.mark.parametrize('credentials', [('', ''), ('fixture-user', 'invalid-password')])
def test_failed_login_returns_empty_sources_without_account_requests(provider, credentials, monkeypatch):
    monkeypatch.setattr(premium.cache, 'cache_get', lambda *args: None)
    notifications = []
    monkeypatch.setattr(premium.control, 'groupedInfoDialog', lambda key, *args, **kwargs: notifications.append(key))
    scraper = provider()
    scraper.user_name, scraper.user_pass = credentials
    monkeypatch.setattr(scraper.api, 'login', lambda *args: (False, 'Invalid credentials'))

    def unexpected_request(*args, **kwargs):
        pytest.fail('An unauthenticated provider contacted an account API')

    monkeypatch.setattr(scraper.req, 'post', unexpected_request)
    rows = scraper.movie('', 'The Matrix', 'The Matrix', [], '1999')
    assert rows == []
    assert scraper.sources(rows, [], []) == []
    assert scraper.resolve('https://example.org/video') is None
    assert notifications
