# yquoter/core/runtime.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Shared async runtime, HTTP retry, and rate-limiting primitives.

Extracted out of the spider layer so reporting, HTTP data sources, and future
adapters can reuse thread-safe async bridging and retry logic without coupling
to any concrete data source implementation.
"""

from __future__ import annotations

import asyncio
import random
import threading
import time
from typing import Awaitable, Dict, Optional, Set, Tuple, TypeVar

import httpx

from yquoter.core.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T")

# Thread-local storage for per-thread event loops, HTTP clients, and semaphores.
_LOCAL = threading.local()

# HTTP status codes eligible for retry (rate-limit and transient server errors).
RETRYABLE_STATUS_CODES: Set[int] = {429, 500, 502, 503, 504}


class TokenBucketRateLimiter:
    """Thread-safe and asyncio-friendly token bucket rate limiter.

    Allows configuring per-source request ceilings (e.g., 10 req/s for SEC
    EDGAR or 200 req/min for Alpaca) without blocking unrelated data sources.
    """

    def __init__(self, rate_per_second: float, capacity: Optional[float] = None) -> None:
        """Initialize the token bucket.

        Args:
            rate_per_second: Sustained token refill rate (> 0).
            capacity: Maximum burst capacity. Defaults to ``max(1.0, rate_per_second)``.
        """
        if rate_per_second <= 0:
            raise ValueError("rate_per_second must be positive.")
        self._rate = float(rate_per_second)
        self._capacity = float(capacity) if capacity is not None else max(1.0, self._rate)
        self._tokens = self._capacity
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def _reserve_wait_seconds(self) -> float:
        """Reserve one token and return the required wait duration in seconds."""
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            if elapsed > 0:
                self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
                self._last_refill = now

            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return 0.0

            deficit = 1.0 - self._tokens
            self._tokens = 0.0
            return deficit / self._rate

    def acquire(self) -> None:
        """Block synchronously until a token is available."""
        wait = self._reserve_wait_seconds()
        if wait > 0:
            time.sleep(wait)

    async def acquire_async(self) -> None:
        """Wait asynchronously until a token is available."""
        wait = self._reserve_wait_seconds()
        if wait > 0:
            await asyncio.sleep(wait)


async def retry_async_get(
    client: httpx.AsyncClient,
    url: str,
    headers: Optional[Dict[str, str]] = None,
    *,
    max_retries: int = 3,
    base_delay: float = 1.0,
    rate_limiter: Optional[TokenBucketRateLimiter] = None,
) -> httpx.Response:
    """Execute an async HTTP GET with exponential backoff and jitter.

    Retries on transient network errors and retryable HTTP status codes
    (429, 5xx). Non-retryable 4xx responses are returned immediately.

    Args:
        client: Active :class:`httpx.AsyncClient`.
        url: Target request URL.
        headers: Optional HTTP request headers.
        max_retries: Maximum retry attempts after the initial attempt.
        base_delay: Base backoff delay in seconds.
        rate_limiter: Optional :class:`TokenBucketRateLimiter` applied before
            each HTTP attempt.

    Returns:
        The :class:`httpx.Response` on success.

    Raises:
        httpx.HTTPError: If all attempts are exhausted.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        if rate_limiter is not None:
            await rate_limiter.acquire_async()
        try:
            resp = await client.get(url, headers=headers)
            if resp.status_code not in RETRYABLE_STATUS_CODES:
                return resp
            await resp.aread()
            last_exc = httpx.HTTPStatusError(
                f"Server error {resp.status_code} for {url}",
                request=resp.request,
                response=resp,
            )
        except (
            httpx.NetworkError,
            httpx.RemoteProtocolError,
            httpx.ConnectError,
            httpx.TimeoutException,
        ) as exc:
            last_exc = exc

        if attempt < max_retries:
            delay = base_delay * (2 ** attempt)
            jitter = random.uniform(-0.25, 0.25) * delay
            actual = max(0.1, delay + jitter)
            logger.warning(
                "HTTP fetch failed (attempt %d/%d): %s. Retrying in %.1fs...",
                attempt + 1,
                max_retries + 1,
                last_exc,
                actual,
            )
            await asyncio.sleep(actual)

    assert last_exc is not None
    raise last_exc


def ensure_event_loop(
    max_concurrency: int = 2,
    timeout: float = 30.0,
) -> Tuple[asyncio.AbstractEventLoop, httpx.AsyncClient, asyncio.Semaphore]:
    """Get or create the per-thread event loop, HTTP client, and semaphore.

    Reuses the running loop when invoked inside an async context; otherwise
    creates a dedicated thread-local event loop so multiple worker threads can
    safely bridge sync callers to async coroutines concurrently.

    Args:
        max_concurrency: Concurrency limit for the thread-local semaphore.
        timeout: Default HTTP client timeout in seconds.

    Returns:
        Tuple of ``(event_loop, async_client, semaphore)``.
    """
    # Check if we are currently inside a running event loop first.
    try:
        running = asyncio.get_running_loop()
        if getattr(_LOCAL, "loop", None) is not running or getattr(_LOCAL, "client", None) is None:
            _LOCAL.loop = running
            _LOCAL.client = httpx.AsyncClient(timeout=timeout)
            _LOCAL.semaphore = asyncio.Semaphore(max_concurrency)
        return _LOCAL.loop, _LOCAL.client, _LOCAL.semaphore
    except RuntimeError:
        pass

    loop: Optional[asyncio.AbstractEventLoop] = getattr(_LOCAL, "loop", None)
    if loop is not None and not loop.is_closed():
        return _LOCAL.loop, _LOCAL.client, _LOCAL.semaphore

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    _LOCAL.loop = loop
    _LOCAL.client = httpx.AsyncClient(timeout=timeout)
    _LOCAL.semaphore = asyncio.Semaphore(max_concurrency)
    return _LOCAL.loop, _LOCAL.client, _LOCAL.semaphore


def run_async(coro: Awaitable[T]) -> T:
    """Execute an async coroutine synchronously on a thread-safe event loop.

    Args:
        coro: Awaitable coroutine to run.

    Returns:
        The coroutine's return value.
    """
    loop, _, _ = ensure_event_loop()
    return loop.run_until_complete(coro)
