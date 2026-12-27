"""Bounded JSON requests, redacted errors, no redirects carrying credentials."""
import json
import http.client
import urllib.error
import urllib.request


class RemoteError(RuntimeError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, token=None, body=None, *, method="GET", timeout=300, headers=None, raw_response=False):
    h = {"Accept": "application/json", **(headers or {})}
    if token:
        h["Authorization"] = "Bearer " + token
    raw = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    if body is not None and not isinstance(body, bytes):
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=raw, headers=h, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            if r.status == 204:
                return None
            data = r.read(16 * 1024 * 1024 + 1)
            if len(data) > 16 * 1024 * 1024:
                raise RemoteError(502, "Remote response too large")
            return data if raw_response else (json.loads(data) if data else None)
    except urllib.error.HTTPError as e:
        # Do not log provider errors: they can contain keys/prompts and proxy URLs.
        status = e.code
        e.close()
        raise RemoteError(status, f"Upstream returned HTTP {status}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, http.client.HTTPException):
        raise RemoteError(502, "Upstream connection failed or timed out") from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RemoteError(502, "Upstream returned invalid JSON") from None
