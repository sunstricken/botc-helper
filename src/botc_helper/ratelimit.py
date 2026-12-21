import time
from dataclasses import dataclass

from fastapi import HTTPException, Request, status


@dataclass
class _Bucket:
    tokens: float
    last_ts: float


class RateLimiter:
    """Simple per-IP in-memory token bucket rate limiter with bounded memory."""

    def __init__(
        self,
        enabled: bool = True,
        max_buckets: int = 10_000,
        stale_after_seconds: float = 1800.0,
    ) -> None:
        self.enabled = enabled
        self.max_buckets = max_buckets
        self.stale_after_seconds = stale_after_seconds
        self._buckets: dict[tuple[str, str], _Bucket] = {}
        self._last_cleanup: float = time.monotonic()

    def bucket_count(self) -> int:
        """Return current number of tracked buckets."""
        return len(self._buckets)

    def cleanup(self, now: float | None = None) -> int:
        """Purge stale buckets and enforce max_buckets cap."""
        current = now if now is not None else time.monotonic()
        removed = 0
        stale_keys = [
            k
            for k, b in self._buckets.items()
            if current - b.last_ts >= self.stale_after_seconds
        ]
        for k in stale_keys:
            self._buckets.pop(k, None)
            removed += 1

        if len(self._buckets) > self.max_buckets:
            overflow = len(self._buckets) - self.max_buckets
            oldest = sorted(self._buckets.items(), key=lambda item: item[1].last_ts)
            for k, _ in oldest[:overflow]:
                self._buckets.pop(k, None)
                removed += 1

        self._last_cleanup = current
        return removed

    def check(
        self,
        bucket_name: str,
        client_ip: str,
        capacity: int,
        refill_per_sec: float,
    ) -> None:
        """Consume 1 token or raise HTTP 429."""
        if not self.enabled:
            return
        now = time.monotonic()
        if (len(self._buckets) > 1000 and now - self._last_cleanup >= 300.0) or (
            len(self._buckets) >= self.max_buckets
        ):
            self.cleanup(now=now)

        key = (bucket_name, client_ip)
        bucket = self._buckets.get(key)
        if bucket is None:
            if len(self._buckets) >= self.max_buckets:
                self.cleanup(now=now)
                if len(self._buckets) >= self.max_buckets:
                    overflow = len(self._buckets) - self.max_buckets + 1
                    oldest = sorted(self._buckets.items(), key=lambda item: item[1].last_ts)
                    for k, _ in oldest[:overflow]:
                        self._buckets.pop(k, None)
            bucket = _Bucket(tokens=float(capacity - 1), last_ts=now)
            self._buckets[key] = bucket
            return

        elapsed = max(0.0, now - bucket.last_ts)
        bucket.tokens = min(float(capacity), bucket.tokens + elapsed * refill_per_sec)
        bucket.last_ts = now
        if bucket.tokens < 1.0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="请求过于频繁，请稍后再试",
            )
        bucket.tokens -= 1.0


def get_client_ip(request: Request, trust_proxy_headers: bool) -> str:
    """Extract client IP, honoring X-Forwarded-For only when trusted."""
    if trust_proxy_headers:
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            return xff.split(",")[0].strip()
        x_real = request.headers.get("x-real-ip", "").strip()
        if x_real:
            return x_real
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
