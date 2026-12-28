"""HTTP access for the metadata sources: caching and rate limiting."""

import os
import threading
import time

import httpx

CONTACT = os.environ.get("METADATA_CONTACT", "").strip()
CACHE_SECONDS = 600
CACHE_ENTRIES = 200

client = httpx.Client(
    timeout=10,
    follow_redirects=True,
    headers={"User-Agent": f"Booooks ({CONTACT})" if CONTACT else "Booooks"},
)


class RateLimit:
    """Allows short bursts, but no more than `rate` requests per second on average."""

    def __init__(self, rate: float, burst: int) -> None:
        self.rate = rate
        self.burst = burst
        self._tokens = float(burst)
        self._updated = time.monotonic()
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            self._tokens = min(self.burst, self._tokens + (now - self._updated) * self.rate)
            self._updated = now
            self._tokens -= 1
            delay = -self._tokens / self.rate
        if delay > 0:
            time.sleep(delay)


_cache: dict[httpx.URL, tuple[float, bytes | None]] = {}


def clear_cache() -> None:
    _cache.clear()


def fetch(url: str, params: dict[str, str] | None = None, limit: RateLimit | None = None):
    """The response body, or None for "404 Not Found". Raises httpx.HTTPError."""
    key = httpx.URL(url, params=params) if params else httpx.URL(url)
    now = time.monotonic()
    cached = _cache.get(key)
    if cached and cached[0] > now:
        return cached[1]

    if limit:
        limit.wait()
    response = client.get(key)
    if response.status_code == 404:
        body = None
    else:
        body = response.raise_for_status().content
    while len(_cache) >= CACHE_ENTRIES:
        _cache.pop(next(iter(_cache)), None)
    _cache.pop(key, None)
    _cache[key] = (now + CACHE_SECONDS, body)
    return body
