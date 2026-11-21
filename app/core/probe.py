"""Container probe using the same Host header as the deployment proxy."""

import os
import sys
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def check(path: str) -> None:
    if path not in {"/healthz", "/readyz"}:
        raise ValueError("Choose /healthz or /readyz")
    host = urlsplit(os.getenv("FRONTEND_URL", "http://localhost")).hostname
    request = Request("http://127.0.0.1:8000" + path, headers={"Host": host})
    with urlopen(request, timeout=8) as response:
        if response.status != 200:
            raise RuntimeError(f"Probe returned HTTP {response.status}")


if __name__ == "__main__":
    check(sys.argv[1])
