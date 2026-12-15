"""Local-server defenses in one ASGI middleware (research R13, contracts/http-api.md)."""

from __future__ import annotations

import hmac
import json
from typing import Any

CSP = ("default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; "
       "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
STATE_CHANGING = {"POST", "PUT", "PATCH", "DELETE"}
TOKEN_HEADER = b"x-pr-token"


def error_body(code: str, message: str, retryable: bool = False) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "retryable": retryable}}


class SecurityMiddleware:
    def __init__(self, app, *, allowed_hosts: set[str], allowed_origins: set[str], token: str):
        self.app = app
        self.allowed_hosts = {h.lower() for h in allowed_hosts}
        self.allowed_origins = {o.lower() for o in allowed_origins}
        self.token = token.encode("utf-8")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        path: str = scope.get("path", "")
        is_api = path.startswith("/api/") or path == "/api"

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                hdrs = [(k, v) for k, v in message.get("headers", [])
                        if not k.lower().startswith(b"access-control-")
                        and k.lower() not in (b"content-security-policy", b"x-content-type-options",
                                              b"referrer-policy", b"cache-control" if is_api else b"-")]
                hdrs += [
                    (b"content-security-policy", CSP.encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"x-frame-options", b"DENY"),
                ]
                if is_api:
                    hdrs.append((b"cache-control", b"no-store"))
                elif path.startswith("/static/") and not any(k.lower() == b"cache-control" for k, _ in hdrs):
                    # Revalidate on every load so edited CSS/JS shows up without a hard refresh.
                    hdrs.append((b"cache-control", b"no-cache"))
                message = {**message, "headers": hdrs}
            await send(message)

        host = headers.get(b"host", b"").decode("latin-1").lower()
        if host not in self.allowed_hosts:
            return await self._reject(send_with_headers, 421, "misdirected_request",
                                      "This server only answers requests addressed to 127.0.0.1 or localhost.")
        origin = headers.get(b"origin")
        if origin is not None and origin.decode("latin-1").lower() not in self.allowed_origins:
            return await self._reject(send_with_headers, 403, "forbidden_origin",
                                      "Requests from other web sites are not allowed.")
        method = scope.get("method", "GET").upper()
        if method in STATE_CHANGING or method == "OPTIONS":
            same_origin = headers.get(b"sec-fetch-site", b"").lower() == b"same-origin"
            if origin is None and not same_origin:
                return await self._reject(send_with_headers, 403, "forbidden_origin",
                                          "Changes are only accepted from the app's own page.")
        if is_api:
            supplied = headers.get(TOKEN_HEADER, b"")
            if not supplied or not hmac.compare_digest(supplied, self.token):
                return await self._reject(send_with_headers, 401, "unauthorized",
                                          "Missing or wrong session token. Reopen the link printed by `philreader`.")
        return await self.app(scope, receive, send_with_headers)

    @staticmethod
    async def _reject(send, status: int, code: str, message: str):
        body = json.dumps(error_body(code, message, False)).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
