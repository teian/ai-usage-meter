"""Small JSON HTTP helper with a descriptive User-Agent and short timeouts."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

from .common import USER_AGENT


def _decode(response) -> tuple[dict[str, Any], dict[str, str]]:
    raw = response.read().decode("utf-8", errors="replace")
    payload = json.loads(raw) if raw.strip() else {}
    if not isinstance(payload, dict):
        raise ValueError("the server returned a non-object JSON response")
    return payload, dict(response.headers.items())


def request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = 10,
) -> tuple[dict[str, Any], dict[str, str]]:
    all_headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        all_headers["Content-Type"] = "application/json"
    if headers:
        all_headers.update(headers)
    request = urllib.request.Request(url, data=data, headers=all_headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return _decode(response)


def request_form(
    url: str,
    form: dict[str, str],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 15,
) -> tuple[dict[str, Any], dict[str, str]]:
    all_headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    if headers:
        all_headers.update(headers)
    data = urllib.parse.urlencode(form).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=all_headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return _decode(response)
