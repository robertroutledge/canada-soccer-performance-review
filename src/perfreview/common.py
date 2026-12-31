"""Paths, configuration and a small cached downloader."""
from __future__ import annotations

import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "cache"
RESULTS = ROOT / "results"
USER_AGENT = "canada-soccer-performance-review (portfolio research project)"


def load_config(name: str = "canada") -> dict:
    return yaml.safe_load((ROOT / "config" / f"{name}.yaml").read_text())


def fetch(url: str, cache_name: str | None = None, refresh: bool = False, tries: int = 4) -> bytes:
    """Download a URL. With cache_name, reuse the local copy when there is one."""
    path = CACHE / cache_name if cache_name else None
    if path and path.exists() and not refresh:
        return path.read_bytes()
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=90) as response:
                body = response.read()
            break
        except urllib.error.HTTPError as error:
            if error.code < 500 and error.code != 429 or attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return body
