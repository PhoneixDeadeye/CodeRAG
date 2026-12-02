"""Verify a public CodeRAG deployment without requiring authenticated access."""

from __future__ import annotations

import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


def fetch(url: str, timeout: float):
    request = Request(url, headers={"User-Agent": "CodeRAG-deployment-check/1.0"})
    return urlopen(request, timeout=timeout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        required=True,
        help="Public HTTPS base URL, e.g. https://app.example.com",
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument(
        "--allow-http", action="store_true", help="Only for local smoke tests"
    )
    args = parser.parse_args()

    base_url = args.url.rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        parser.error("--url must be an absolute HTTP(S) URL")
    if parsed.scheme != "https" and not args.allow_http:
        parser.error(
            "a public deployment must use HTTPS; use --allow-http only locally"
        )

    try:
        with fetch(f"{base_url}/health", args.timeout) as response:
            if response.status != 200:
                raise RuntimeError(f"health endpoint returned HTTP {response.status}")
            payload = json.loads(response.read().decode("utf-8"))
            if payload.get("status") != "healthy":
                raise RuntimeError(f"unexpected health payload: {payload}")
            headers = response.headers
    except (HTTPError, URLError, TimeoutError, ValueError, RuntimeError) as exc:
        print(f"Deployment verification failed: {exc}", file=sys.stderr)
        return 1

    required_headers = {
        "Content-Security-Policy",
        "X-Content-Type-Options",
        "Referrer-Policy",
    }
    if parsed.scheme == "https":
        required_headers.add("Strict-Transport-Security")
    missing_headers = sorted(
        header for header in required_headers if not headers.get(header)
    )
    if missing_headers:
        print(
            f"Deployment verification failed: missing security headers: {', '.join(missing_headers)}",
            file=sys.stderr,
        )
        return 1

    print(
        f"Deployment verification passed: {base_url} is healthy and has required security headers."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
