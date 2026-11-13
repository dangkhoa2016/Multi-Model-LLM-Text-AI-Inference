#!/usr/bin/env python3
"""Explicit GET-only post-deployment check; no GPU request or token logging.

Never follow redirects with credentials. Use the target gateway's HTTPS URL.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def private_token(path: Path) -> str:
    spec = importlib.util.spec_from_file_location("private_rotation", Path(__file__).with_name("rotate_api_tokens.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_token(path)


def check(base_url: str, token: str) -> dict:
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Do not include userinfo, query or fragment in gateway URL")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in
                                           {"localhost", "127.0.0.1", "::1"}):
        raise ValueError("Only HTTPS remote gateways and local HTTP are supported")
    if not parsed.netloc or parsed.path not in ("", "/"):
        raise ValueError("Use an explicit gateway root URL")
    opener = urllib.request.build_opener(_NoRedirect())
    base = base_url.rstrip("/")
    outcomes = {}
    for route, require_auth in (("/health", False), ("/v1/models", False),
                                ("/v1/ops/metrics", True)):
        request = urllib.request.Request(base + route, headers=(
            {"Authorization": "Bearer " + token} if require_auth else {}))
        try:
            with opener.open(request, timeout=15) as response:
                if response.status != 200 or len(response.read(65537)) > 65536:
                    raise ValueError("Unexpected GET response")
            outcomes[route] = 200
        except (urllib.error.HTTPError, urllib.error.URLError, ValueError):
            raise ValueError("Gateway GET-only verification failed; check private operator logs") from None
    return {"checks": outcomes, "method": "GET-only", "gpu_invoked": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--owner-token-file", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(check(args.base_url, private_token(args.owner_token_file)), sort_keys=True))
        return 0
    except (ValueError, OSError):
        print("GET-only verification failed; URL, credentials and details withheld", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
