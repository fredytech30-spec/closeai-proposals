from __future__ import annotations

import ipaddress
import logging
import math
import re
import threading
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, JsonResponse

logger = logging.getLogger("closeai")

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT_KEY_PREFIX = "closeai:ratelimit"


def _resolve_request_id(request: HttpRequest) -> str:
    incoming = (request.META.get("HTTP_X_REQUEST_ID") or "").strip()
    if incoming and _REQUEST_ID_RE.match(incoming):
        return incoming
    return uuid.uuid4().hex


def _extract_client_ip(request: HttpRequest) -> str:
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
    candidates: list[str] = []
    if forwarded_for:
        candidates.append(forwarded_for.split(",", 1)[0].strip())
    remote_addr = (request.META.get("REMOTE_ADDR") or "").strip()
    if remote_addr:
        candidates.append(remote_addr)

    for candidate in candidates:
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return "unknown"


class SimpleCorsMiddleware:
    """Zero-dependency CORS middleware driven by settings.CORS_ALLOWED_ORIGINS."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.method == "OPTIONS":
            response = HttpResponse(status=200)
        else:
            response = self.get_response(request)

        origin = (request.headers.get("Origin") or "").strip()
        allowed_origins = set(getattr(settings, "CORS_ALLOWED_ORIGINS", ()))
        allow_all = bool(getattr(settings, "CORS_ALLOW_ALL_ORIGINS", False))

        if origin and origin in allowed_origins:
            response["Access-Control-Allow-Origin"] = origin
        elif allow_all:
            response["Access-Control-Allow-Origin"] = "*"

        if not allow_all or (origin and origin in allowed_origins):
            existing_vary = response.get("Vary", "")
            if "Origin" not in existing_vary:
                response["Vary"] = f"{existing_vary}, Origin".strip(", ")

        response["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        response["Access-Control-Allow-Headers"] = (
            "Content-Type, Authorization, X-Requested-With, X-Request-ID"
        )
        response["Access-Control-Expose-Headers"] = (
            "X-Request-ID, X-RateLimit-Limit, X-RateLimit-Remaining, "
            "X-RateLimit-Reset, Retry-After, X-Export-Count"
        )
        response["Access-Control-Max-Age"] = "86400"
        return response


class SecurityHeadersMiddleware:
    """Attach X-Request-ID correlation and hardened HTTP security/cache headers."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request_id = _resolve_request_id(request)
        request.request_id = request_id  # type: ignore[attr-defined]

        response = self.get_response(request)
        response["X-Request-ID"] = request_id
        response.setdefault("X-Content-Type-Options", "nosniff")
        response["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.setdefault("X-Frame-Options", "DENY")
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.setdefault("Cross-Origin-Resource-Policy", "cross-origin")

        if request.path.startswith("/api/"):
            response.setdefault("Cache-Control", "no-store")
            if "no-store" in response.get("Cache-Control", ""):
                response.setdefault("Pragma", "no-cache")

        return response


class SlidingWindowRateLimitMiddleware:
    """Cache-backed sliding-window rate limiter emitting 429 + Retry-After headers."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if not getattr(settings, "RATE_LIMIT_ENABLED", True) or request.method == "OPTIONS":
            return self.get_response(request)

        exempt_paths = set(getattr(settings, "RATE_LIMIT_EXEMPT_PATHS", ("/api/health/",)))
        if request.path in exempt_paths:
            return self.get_response(request)

        limit = max(1, int(getattr(settings, "RATE_LIMIT_REQUESTS", 120)))
        window_seconds = max(1, int(getattr(settings, "RATE_LIMIT_WINDOW_SECONDS", 60)))
        client_ip = _extract_client_ip(request)
        cache_key = f"{_RATE_LIMIT_KEY_PREFIX}:{client_ip}"
        now = time.time()
        cutoff = now - window_seconds

        with _RATE_LIMIT_LOCK:
            raw_timestamps = cache.get(cache_key)
            if isinstance(raw_timestamps, list):
                timestamps = [float(ts) for ts in raw_timestamps if float(ts) > cutoff]
            else:
                timestamps = []

            if len(timestamps) >= limit:
                oldest = timestamps[0]
                retry_after = max(1, math.ceil((oldest + window_seconds) - now))
                reset_epoch = int(math.ceil(oldest + window_seconds))
                request_id = getattr(request, "request_id", "")
                logger.warning(
                    "rate_limit_exceeded request_id=%s ip=%s path=%s limit=%s window=%s retry_after=%s",
                    request_id,
                    client_ip,
                    request.path,
                    limit,
                    window_seconds,
                    retry_after,
                )
                response = JsonResponse(
                    {
                        "error": "Rate limit exceeded. Please retry later.",
                        "code": "rate_limit_exceeded",
                        "status": 429,
                        "details": {
                            "limit": limit,
                            "window_seconds": window_seconds,
                            "retry_after": retry_after,
                        },
                    },
                    status=429,
                )
                response["Retry-After"] = str(retry_after)
                response["X-RateLimit-Limit"] = str(limit)
                response["X-RateLimit-Remaining"] = "0"
                response["X-RateLimit-Reset"] = str(reset_epoch)
                return response

            timestamps.append(now)
            cache.set(cache_key, timestamps, timeout=window_seconds + 5)
            remaining = max(0, limit - len(timestamps))
            reset_epoch = int(math.ceil(timestamps[0] + window_seconds))

        response = self.get_response(request)
        response["X-RateLimit-Limit"] = str(limit)
        response["X-RateLimit-Remaining"] = str(remaining)
        response["X-RateLimit-Reset"] = str(reset_epoch)
        return response
