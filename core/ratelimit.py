"""Small in-process sliding-window limiter (single instance). Phase 5/8 replaces the store with Redis.
Per-account lockout (in the database) is the primary brute-force defence and does not depend on this."""
import threading
import time

_hits: dict[str, list[float]] = {}
_lock = threading.Lock()


def rate_limit(key: str, limit: int, window_sec: float) -> tuple[bool, int]:
    now = time.monotonic()
    with _lock:
        arr = [t for t in _hits.get(key, []) if now - t < window_sec]
        if len(arr) >= limit:
            _hits[key] = arr
            return False, int(window_sec - (now - arr[0])) + 1
        arr.append(now)
        _hits[key] = arr
        if len(_hits) > 10_000:
            for k in [k for k, v in _hits.items() if not any(now - t < window_sec for t in v)]:
                del _hits[k]
    return True, 0


def reset_rate_limits():
    with _lock:
        _hits.clear()
