"""Check public process health and the authentication boundary after deployment."""
from __future__ import annotations

import argparse
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def get(url):
    try:
        with urlopen(Request(url, headers={"Accept": "application/json"}), timeout=20) as response:
            return response.status, dict(response.headers), response.read()
    except HTTPError as error:
        return error.code, dict(error.headers), error.read()


def check(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Use an HTTPS application URL without credentials or query parameters")
    base = url.rstrip("/")
    status, _, body = get(base + "/healthz")
    if status != 200 or json.loads(body) != {"status": "ok"}:
        raise RuntimeError("Deployment process health is not ready")
    for path in ("/", "/api/overview"):
        status, headers, _ = get(base + path)
        normalized = {key.lower(): value for key, value in headers.items()}
        if status != 401 or not normalized.get("www-authenticate", "").lower().startswith("basic "):
            raise RuntimeError("Deployment authentication boundary did not pass")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    args = parser.parse_args()
    for attempt in range(12):
        try:
            check(args.url)
            print("Deployment smoke checks passed: healthy process and protected dashboard/API.")
            return 0
        except (RuntimeError, URLError, TimeoutError, json.JSONDecodeError):
            if attempt == 11:
                raise SystemExit("Deployment smoke checks failed; inspect the release and app logs.") from None
            time.sleep(5)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
