import time
from dataclasses import dataclass

from fastapi import HTTPException, Request, status


@dataclass
class _Bucket:
    tokens: float
    last_ts: float


class RateLimiter:
    """Simple per-IP in-memory token bucket rate limiter."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._buckets: dict[tuple[str, str], _Bucket] = {}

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
        key = (bucket_name, client_ip)
        bucket = self._buckets.get(key)
        if bucket is None:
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
