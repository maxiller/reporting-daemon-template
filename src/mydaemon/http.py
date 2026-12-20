"""Thin HTTP layer: retries (429, 5xx, connection errors), 401/403 -> AuthError, redacted DEBUG logs."""

from __future__ import annotations

import logging
import random
import time
from typing import Any

import requests

log = logging.getLogger(__name__)

# Statuses that are worth retrying: rate limits and transient server errors.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_BODY_SNIPPET = 600

# DEBUG logging limits: bodies are clipped so a single log record stays readable.
_LOG_BODY_MAX = 8000
_SECRET_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "api-key",
        "private-token",
        "x-auth-token",
    }
)


def _clip(value: object, limit: int = _LOG_BODY_MAX) -> str:
    """Render a payload for a debug record, truncated to ``limit`` characters."""
    text = "" if value is None else str(value)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}… ({len(text)} chars total)"


def _redacted_headers(headers: dict[str, str] | None) -> dict[str, str]:
    """Copy headers with credentials masked, so DEBUG logs never leak secrets."""
    if not headers:
        return {}
    masked: dict[str, str] = {}
    for name, value in headers.items():
        if name.lower() in _SECRET_HEADERS:
            scheme = value.split(" ", 1)[0] if " " in value else ""
            masked[name] = f"{scheme} ***".strip() if scheme else "***"
        else:
            masked[name] = value
    return masked


class HttpError(Exception):
    """A remote API call failed in a way the caller cannot ignore."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        url: str | None = None,
        body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.url = url
        self.body = body


class AuthError(HttpError):
    """Credentials were rejected (HTTP 401/403)."""


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def _error_for(response: requests.Response) -> HttpError:
    body = (response.text or "")[:_BODY_SNIPPET]
    message = f"{response.request.method} {response.url} -> HTTP {response.status_code}"
    if body:
        message = f"{message}: {body.strip()}"
    cls = AuthError if response.status_code in (401, 403) else HttpError
    return cls(message, status=response.status_code, url=response.url, body=body)


def json_body(response: requests.Response) -> Any:
    """Parse a successful response body as JSON.

    A non-JSON body (a login page behind SSO, an HTML error page, an empty
    response) becomes an :class:`HttpError` naming the URL and status instead
    of a bare ``JSONDecodeError``.
    """
    try:
        return response.json()
    except ValueError as exc:
        body = (response.text or "")[:_BODY_SNIPPET]
        message = (
            f"{response.request.method} {response.url} -> HTTP "
            f"{response.status_code}: response is not JSON"
        )
        if body:
            message = f"{message}: {body.strip()}"
        raise HttpError(
            message, status=response.status_code, url=response.url, body=body
        ) from exc


def request(
    session: requests.Session,
    method: str,
    url: str,
    *,
    attempts: int = 4,
    base_delay: float = 1.0,
    timeout: float = 30.0,
    **kwargs: Any,
) -> requests.Response:
    """Perform a request, retrying transient failures with exponential backoff.

    Raises :class:`HttpError` (or :class:`AuthError` for 401/403) once the
    request finally fails. Successful responses are returned as-is.
    """
    delay = base_delay
    for attempt in range(1, attempts + 1):
        if log.isEnabledFor(logging.DEBUG):
            merged_headers = dict(session.headers)
            merged_headers.update(kwargs.get("headers") or {})
            log.debug(
                "HTTP request: %s %s (attempt %d/%d) headers=%s params=%s json=%s data=%s",
                method,
                url,
                attempt,
                attempts,
                _redacted_headers(merged_headers),
                kwargs.get("params"),
                _clip(kwargs.get("json")),
                _clip(kwargs.get("data")),
            )

        started = time.monotonic()
        try:
            response = session.request(method, url, timeout=timeout, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            log.debug(
                "HTTP transport error: %s %s (attempt %d/%d) after %.3fs: %s",
                method,
                url,
                attempt,
                attempts,
                time.monotonic() - started,
                exc,
            )
            if attempt == attempts:
                raise HttpError(
                    f"{method} {url} failed after {attempts} attempts: {exc}", url=url
                ) from exc
            log.warning(
                "%s %s: %s (attempt %d/%d), retrying in %.1fs",
                method,
                url,
                exc.__class__.__name__,
                attempt,
                attempts,
                delay,
            )
        else:
            elapsed = time.monotonic() - started
            if log.isEnabledFor(logging.DEBUG):
                body = response.text if response.content else ""
                log.debug(
                    "HTTP response: %s %s -> HTTP %d %s in %.3fs (%d bytes)%s",
                    method,
                    url,
                    response.status_code,
                    response.reason or "",
                    elapsed,
                    len(response.content or b""),
                    "" if not body else ": " + _clip(body),
                )
            if response.status_code in RETRY_STATUSES and attempt < attempts:
                wait = _retry_after_seconds(response.headers.get("Retry-After")) or delay
                log.warning(
                    "%s %s -> HTTP %d (attempt %d/%d), retrying in %.1fs",
                    method,
                    url,
                    response.status_code,
                    attempt,
                    attempts,
                    wait,
                )
                time.sleep(wait)
                delay *= 2
                continue
            if response.status_code >= 400:
                raise _error_for(response)
            return response

        # Backoff before the next attempt on connection-level failures.
        time.sleep(delay + random.uniform(0, 0.3))
        delay *= 2

    # Unreachable: the loop either returns or raises. Kept for type checkers.
    raise HttpError(f"{method} {url} failed", url=url)
