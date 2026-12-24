"""Exceptions raised when archive.org will not or cannot capture a page."""


class CachedPage(Exception):
    """Raised when archive.org declines to make a new capture and instead returns the cached version of most recent archive."""


class WaybackRuntimeError(Exception):
    """A generic error returned by the Wayback Machine."""


class BlockedByRobots(WaybackRuntimeError):
    """Raised when archive.org has been blocked by the site's robots.txt."""


class BadGateway(WaybackRuntimeError):
    """Raised when you receive a 502 bad gateway status code."""


class Unauthorized(WaybackRuntimeError):
    """Raised when you receive a 401 unauthorized status code."""


class Forbidden(WaybackRuntimeError):
    """Raised when you receive a 403 forbidden status code."""


class TooManyRequests(WaybackRuntimeError):
    """Raised when you have exceeded the throttle on request frequency."""


class UnknownError(WaybackRuntimeError):
    """Raised when you receive a 520 unknown status code."""
