import os
import random

import pytest

import savepagenow
from savepagenow.exceptions import WaybackRuntimeError

SITE_LIST = [
    "https://palewi.re/docs/first-django-admin/",
    "https://palewi.re/docs/first-github-scraper/",
    "https://palewi.re/docs/first-pull-request/",
    "https://palewi.re/docs/first-python-notebook/",
    "https://palewi.re/docs/first-visual-story/",
    "https://palewi.re/docs/air-quality-index/",
    "https://bln-python-client.readthedocs.io/",
]


def _skip_if_wayback_down(error: WaybackRuntimeError) -> None:
    """Skip the current test when the Wayback Machine itself is failing.

    A 5xx answer from archive.org means the service is down or overloaded, which
    says nothing about this library. Any other error is re-raised.

    Args:
        error: The exception raised by a live capture call.

    Returns:
        None. Raises ``pytest.skip.Exception`` for a 5xx answer, otherwise
        re-raises ``error``.

    Examples:
        >>> # inside a test:
        >>> # except WaybackRuntimeError as error:
        >>> #     _skip_if_wayback_down(error)
    """
    details = error.args[0] if error.args else {}
    status = details.get("status_code") if isinstance(details, dict) else None
    if isinstance(status, int) and status >= 500:
        pytest.skip(f"The Wayback Machine returned HTTP {status}")
    raise error


def test_capture():
    """Test the basic function of retrieving a URL from Wayback."""
    url = random.choice(SITE_LIST)
    try:
        archive_url, _ = savepagenow.capture_or_cache(url)
    except WaybackRuntimeError as error:
        _skip_if_wayback_down(error)
    assert archive_url.startswith("https://web.archive.org/")


@pytest.mark.skipif(
    not (os.getenv("SAVEPAGENOW_ACCESS_KEY") and os.getenv("SAVEPAGENOW_SECRET_KEY")),
    reason="needs SAVEPAGENOW_ACCESS_KEY and SAVEPAGENOW_SECRET_KEY, which Dependabot and fork pull requests do not receive",
)
def test_auth_capture():
    """Test the retrieval of URL from Wayback with authentication."""
    url = random.choice(SITE_LIST)
    try:
        archive_url = savepagenow.capture(url, authenticate=True, accept_cache=True)
    except WaybackRuntimeError as error:
        _skip_if_wayback_down(error)
    assert archive_url.startswith("https://web.archive.org/")


def test_link_header_fallback_timegate(monkeypatch):
    """When memento is missing, fall back to timegate in Link header."""

    class DummyResponse:
        def __init__(self):
            self.status_code = 200
            self.headers = {
                "Link": '<https://example.com>; rel="original", '
                '<https://web.archive.org/web/timemap/link/https://example.com>; rel="timemap"; type="application/link-format", '
                '<https://web.archive.org/web/https://example.com>; rel="timegate"'
            }
            self.content = b""

    def fake_get(*args, **kwargs):
        return DummyResponse()

    monkeypatch.setattr(savepagenow.api.requests, "get", fake_get)

    archive_url = savepagenow.capture("https://example.com")
    assert archive_url == "https://web.archive.org/web/https://example.com"


def test_link_header_fallback_missing(monkeypatch):
    """Raise clear runtime error when no usable Link targets exist."""

    class DummyResponse:
        def __init__(self):
            self.status_code = 200
            self.headers = {"Link": '<https://example.com>; rel="original"'}
            self.content = b""

    def fake_get(*args, **kwargs):
        return DummyResponse()

    monkeypatch.setattr(savepagenow.api.requests, "get", fake_get)

    with pytest.raises(WaybackRuntimeError):
        savepagenow.capture("https://example.com")
