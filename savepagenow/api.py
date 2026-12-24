"""Capture web pages with the Internet Archive's Save Page Now service."""

from __future__ import annotations

import os
import typing
from urllib.parse import urljoin

import click
import requests
from requests.utils import parse_header_links

from .exceptions import (
    BadGateway,
    BlockedByRobots,
    CachedPage,
    Forbidden,
    TooManyRequests,
    Unauthorized,
    UnknownError,
    WaybackRuntimeError,
)

DEFAULT_USER_AGENT = "savepagenow (https://github.com/palewire/savepagenow)"


def capture(
    target_url: str,
    user_agent: str = DEFAULT_USER_AGENT,
    accept_cache: bool = False,
    timeout: int = 120,
    authenticate: bool = False,
) -> str:
    """Archive the provided URL using archive.org's Wayback Machine.

    Raises a CachedPage exception if archive.org declines to conduct a new
    capture and returns a previous snapshot instead.

    To silence that exception, pass into True to the `accept_cache` keyword
    argument.

    By default the request is anonymous. Pass the `authenticate` flag to
    login the request. It will use the `SAVEPAGENOW_ACCESS_KEY` and `SAVEPAGENOW_SECRET_KEY`
    environment variables to authenticate the request.

    Args:
        target_url: The URL to archive.
        user_agent: The User-Agent header to send with the request.
        accept_cache: If True, return a cached capture instead of raising
            CachedPage.
        timeout: Seconds to wait for archive.org to respond.
        authenticate: If True, log in with the access and secret keys from the
            environment.

    Returns:
        The archive.org URL where the capture is stored.

    Raises:
        ValueError: If `authenticate` is True and the access key or secret key
            is not set in the environment.
        BlockedByRobots: If archive.org is blocked by the page's robots.txt.
        WaybackRuntimeError: If archive.org reports a runtime error or returns
            no usable capture location.
        Unauthorized: If archive.org rejects the access key or secret.
        Forbidden: If archive.org responds with a 403 status code.
        TooManyRequests: If archive.org responds with a 429 status code.
        BadGateway: If archive.org responds with a 502 status code.
        UnknownError: If archive.org responds with a 520 status code.
        CachedPage: If archive.org returns a cached capture and `accept_cache`
            is False.

    Examples:
        >>> archive_url = capture("https://example.com")  # doctest: +SKIP
        >>> archive_url.startswith("https://web.archive.org/")  # doctest: +SKIP
        True
    """
    # Put together the URL that will save our request
    domain = "https://web.archive.org"
    save_url = urljoin(domain, "/save/")
    request_url = save_url + target_url

    # Access Keys for Internet Archive API
    if authenticate:
        access_key = os.getenv("SAVEPAGENOW_ACCESS_KEY")
        secret_key = os.getenv("SAVEPAGENOW_SECRET_KEY")
        if not (access_key and secret_key):
            raise ValueError(
                "You must set SAVEPAGENOW_ACCESS_KEY and SAVEPAGENOW_SECRET_KEY environment variables to use the authenticate flag"
            )
        headers = {
            "Accept": "application/json",
            "User-Agent": user_agent,
            "Authorization": f"LOW {access_key}:{secret_key}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
    else:
        headers = {
            "User-Agent": user_agent,
        }

    # Make the request
    response = requests.get(request_url, headers=headers, timeout=timeout)

    # If it has an error header, raise that.
    has_error_header = "X-Archive-Wayback-Runtime-Error" in response.headers
    if has_error_header:
        error_header = response.headers["X-Archive-Wayback-Runtime-Error"]
        if error_header == "RobotAccessControlException: Blocked By Robots":
            raise BlockedByRobots("archive.org returned blocked by robots.txt error")
        raise WaybackRuntimeError(error_header)

    # If it has an error code, raise that
    status_code = response.status_code
    if status_code == 401:
        raise Unauthorized("Your archive.org access key and/or secret is not valid")
    if status_code == 403:
        raise Forbidden(response.headers)
    if status_code == 429:
        raise TooManyRequests(response.headers)
    if status_code == 502:
        raise BadGateway(response.headers)
    if status_code == 520:
        raise UnknownError(response.headers)

    # If there's a content-location header in the response, we will use that.
    try:
        content_location = response.headers["Content-Location"]
        archive_url = domain + content_location
    except KeyError:
        # If there's not, try to parse out a Link header with a prioritized fallback.
        header_links = parse_header_links(response.headers.get("Link", ""))

        # Prefer memento, then timegate links.
        archive_url = None
        for rel in ("memento", "timegate"):
            match = next((h for h in header_links if h.get("rel") == rel), None)
            if match and match.get("url"):
                archive_url = match["url"]
                break

        if not archive_url:
            # If neither of those things works throw this error.
            raise WaybackRuntimeError({
                "status_code": response.status_code,
                "headers": response.headers,
                "content": response.content,
            })

    # Determine if the response was cached
    cached = (
        "X-Page-Cache" in response.headers and response.headers["X-Page-Cache"] == "HIT"
    )

    # If it was cached and we're not allowing that, throw an error
    if cached and not accept_cache:
        msg = f"archive.org returned a cache of this page: {archive_url}"
        raise CachedPage(msg)

    # Finally, return the archived URL
    return archive_url


def capture_or_cache(
    target_url: str,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: int = 120,
    authenticate: bool = False,
) -> tuple[str, bool]:
    """Archive the provided URL, unless the page has been recently captured.

    If the boolean in the result is True, archive.org conducted a new capture.
    If it is False, archive.org has returned a recently cached capture instead,
    likely taken in the previous minutes.

    Args:
        target_url: The URL to archive.
        user_agent: The User-Agent header to send with the request.
        timeout: Seconds to wait for archive.org to respond.
        authenticate: If True, log in with the access and secret keys from the
            environment.

    Returns:
        A tuple with the archive.org URL where the capture is stored, along
        with a boolean indicating if a new capture was conducted.

    Examples:
        >>> url, created = capture_or_cache("https://example.com")  # doctest: +SKIP
        >>> created
        True
    """
    try:
        return (
            capture(
                target_url,
                user_agent=user_agent,
                accept_cache=False,
                timeout=timeout,
                authenticate=authenticate,
            ),
            True,
        )
    except CachedPage:
        return (
            capture(
                target_url,
                user_agent=user_agent,
                accept_cache=True,
                timeout=timeout,
                authenticate=authenticate,
            ),
            False,
        )


@click.command(
    help=(
        "Archive the provided URL using archive.org's Wayback Machine.\n\n"
        "Raises a CachedPage exception if archive.org declines to "
        "conduct a new capture and returns a previous snapshot instead."
    )
)
@click.argument("url")
@click.option("-ua", "--user-agent", help="User-Agent header for the web request")
@click.option("-c", "--accept-cache", help="Accept and return cached URL", is_flag=True)
@click.option("-t", "--timeout", help="How long to wait for a request", default="120")
@click.option(
    "-a",
    "--authenticate",
    help="Allows you to run saves with authentication",
    is_flag=True,
)
def cli(
    url: str,
    user_agent: str | None = None,
    accept_cache: bool = False,
    timeout: str = "120",
    authenticate: bool = False,
) -> None:
    """Archive the provided URL using archive.org's Wayback Machine.

    Raises a CachedPage exception if archive.org declines to
    conduct a new capture and returns a previous snapshot instead.

    Args:
        url: The URL to archive.
        user_agent: The User-Agent header to send with the request.
        accept_cache: If True, accept and return a cached capture.
        timeout: Seconds to wait for a request, given as text.
        authenticate: If True, log in with the keys from the environment.
    """
    kwargs: dict[str, typing.Any] = {}
    if user_agent:
        kwargs["user_agent"] = user_agent
    if accept_cache:
        kwargs["accept_cache"] = accept_cache
    if authenticate:
        kwargs["authenticate"] = authenticate
    kwargs["timeout"] = int(timeout)
    archive_url = capture(url, **kwargs)
    click.echo(archive_url)


if __name__ == "__main__":
    cli()
