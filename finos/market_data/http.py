"""Shared HTTP client with rate limiting, retries and exponential backoff."""

import json
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .base import ProviderError

SENSITIVE_PARAMS = {"apikey", "api_key", "token", "key", "access_key", "secret", "password"}
MAX_BYTES = 4_000_000


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RateLimiter:
    """Per-provider call spacing plus a simple sliding-window budget."""

    def __init__(self, max_calls=120, period=60.0, *, sleep=time.sleep, clock=time.monotonic):
        self.max_calls = max(1, int(max_calls))
        self.period = max(0.0, float(period))
        self.sleep = sleep
        self.clock = clock
        self._calls = []
        self._lock = threading.Lock()

    def acquire(self):
        if self.period <= 0:
            return
        wait = 0.0
        with self._lock:
            now = self.clock()
            self._calls = [stamp for stamp in self._calls if now - stamp < self.period]
            if len(self._calls) >= self.max_calls:
                wait = self.period - (now - self._calls[0])
                if wait > 0:
                    self.sleep(wait)
                    now = self.clock()
                    self._calls = [stamp for stamp in self._calls if now - stamp < self.period]
            self._calls.append(self.clock())
        if wait <= 0:
            return


def sanitize_url(url, params=None):
    """Remove credential query values before a URL is logged or returned in an error."""
    parts = urlsplit(url)
    query = parts.query
    if params:
        clean = {key: ("***" if key.lower() in SENSITIVE_PARAMS else value) for key, value in params.items()}
        query = urlencode(clean, doseq=True)
    else:
        from urllib.parse import parse_qsl  # noqa: PLC0415

        pairs = parse_qsl(query, keep_blank_values=True)
        query = urlencode([(key, "***" if key.lower() in SENSITIVE_PARAMS else value) for key, value in pairs])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def quota_from_headers(headers):
    lower = {str(key).lower(): str(value) for key, value in (headers or {}).items()}
    result = {"remaining": None, "limit": None, "reset": None}
    for name in ("x-ratelimit-remaining", "x-rate-limit-remaining", "ratelimit-remaining", "x-calls-remaining"):
        if name in lower:
            try:
                result["remaining"] = int(lower[name])
            except ValueError:
                pass
            break
    for name in ("x-ratelimit-limit", "x-rate-limit-limit", "ratelimit-limit", "x-calls-limit"):
        if name in lower:
            try:
                result["limit"] = int(lower[name])
            except ValueError:
                pass
            break
    for name in ("x-ratelimit-reset", "x-rate-limit-reset", "ratelimit-reset", "retry-after"):
        if name in lower:
            result["reset"] = lower[name]
            break
    return result


class HttpClient:
    def __init__(self, provider, *, timeout=15, max_retries=2, backoff=0.25,
                 sleep=time.sleep, clock=time.monotonic, rate_limit=(120, 60.0),
                 opener=None, max_bytes=MAX_BYTES):
        self.provider = provider
        self.timeout = timeout
        self.max_retries = max(0, int(max_retries))
        self.backoff = max(0.0, float(backoff))
        self.sleep = sleep
        self.clock = clock
        self.max_bytes = max_bytes
        self.limiter = RateLimiter(rate_limit[0], rate_limit[1], sleep=sleep, clock=clock)
        self.opener = opener or build_opener(NoRedirects())
        self.last_headers = {}
        self.last_quota = {"remaining": None, "limit": None, "reset": None}
        self.last_endpoint = ""
        self.last_status = None
        self._lock = threading.Lock()

    def request(self, url, *, params=None, headers=None, method="GET", data=None,
                timeout=None, parse_json=True):
        query_url = url
        if params:
            clean_params = {key: value for key, value in params.items() if value is not None}
            if clean_params:
                query_url = url + ("&" if "?" in url else "?") + urlencode(clean_params, doseq=True)
        safe_url = sanitize_url(query_url)
        secret_values = [
            str(value) for key, value in (params or {}).items()
            if key.lower() in SENSITIVE_PARAMS and value not in (None, "")
        ]
        request_headers = {"Accept": "application/json", "User-Agent": "FinOS/1.0 (market data; educational project)"}
        request_headers.update(headers or {})
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        attempts = self.max_retries + 1
        last_error = None
        for attempt in range(attempts):
            self.limiter.acquire()
            request = Request(query_url, data=body, headers=request_headers, method=method)
            try:
                with self.opener.open(request, timeout=timeout or self.timeout) as response:
                    payload = response.read(self.max_bytes + 1)
                    status = getattr(response, "status", 200)
                    response_headers = dict(getattr(response, "headers", {}) or {})
                if len(payload) > self.max_bytes:
                    raise ProviderError(self.provider, "response was too large", endpoint=safe_url)
                with self._lock:
                    self.last_headers = response_headers
                    self.last_quota = quota_from_headers(response_headers)
                    self.last_endpoint = safe_url
                    self.last_status = status
                if not parse_json:
                    return payload
                try:
                    return json.loads(payload.decode("utf-8"))
                except (UnicodeDecodeError, ValueError) as error:
                    raise ProviderError(self.provider, "provider returned invalid JSON", endpoint=safe_url) from error
            except HTTPError as error:
                headers_lower = dict(getattr(error, "headers", {}) or {})
                status = getattr(error, "code", None)
                with self._lock:
                    self.last_headers = headers_lower
                    self.last_quota = quota_from_headers(headers_lower)
                    self.last_endpoint = safe_url
                    self.last_status = status
                detail = ""
                try:
                    raw = error.read(1024)
                    parsed = json.loads(raw.decode("utf-8", "replace"))
                    if isinstance(parsed, dict):
                        info = parsed.get("error", parsed)
                        if isinstance(info, dict):
                            detail = str(info.get("message") or info.get("code") or info.get("error") or "")[:160]
                        elif isinstance(info, str):
                            detail = info[:160]
                except Exception:  # noqa: BLE001 - error body is best effort
                    pass
                for secret in secret_values:
                    detail = detail.replace(secret, "***")
                reason = f"HTTP {status}" + (f" ({detail})" if detail else "")
                retryable = status == 429 or (status is not None and status >= 500)
                last_error = ProviderError(self.provider, reason, retryable=retryable,
                                           status_code=status, endpoint=safe_url)
                if not retryable or attempt == attempts - 1:
                    raise last_error from error
                retry_after = headers_lower.get("Retry-After") or headers_lower.get("retry-after")
                delay = self.backoff * (2 ** attempt)
                try:
                    if retry_after is not None:
                        delay = min(30.0, max(delay, float(retry_after)))
                except (TypeError, ValueError):
                    pass
                self.sleep(delay)
            except (URLError, TimeoutError, OSError) as error:
                last_error = ProviderError(self.provider, f"network error: {getattr(error, 'reason', error)}",
                                           retryable=True, endpoint=safe_url)
                if attempt == attempts - 1:
                    raise last_error from error
                self.sleep(self.backoff * (2 ** attempt))
            except ProviderError:
                raise
        raise last_error or ProviderError(self.provider, "request failed", endpoint=safe_url)

    def get_json(self, url, *, params=None, headers=None, timeout=None):
        return self.request(url, params=params, headers=headers, timeout=timeout, parse_json=True)

    def get_bytes(self, url, *, params=None, headers=None, timeout=None):
        return self.request(url, params=params, headers=headers, timeout=timeout, parse_json=False)

    def post_json(self, url, *, data=None, headers=None, timeout=None):
        return self.request(url, method="POST", data=data, headers=headers, timeout=timeout, parse_json=True)
