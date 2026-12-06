"""Shared readiness polling, API key discovery, and HTTP helpers."""

from __future__ import annotations

import configparser
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx


def wait_for_file(path: Path, *, timeout: float = 90.0, interval: float = 1.0) -> Path:
    """Wait until a container-generated config file exists and is non-empty."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.stat().st_size > 0:
            return path
        time.sleep(interval)
    raise TimeoutError(f"Timed out waiting for config file: {path}")


def wait_for_http(
    url: str,
    *,
    timeout: float = 120.0,
    interval: float = 1.5,
) -> None:
    """Wait until an HTTP endpoint responds with status < 500."""
    deadline = time.monotonic() + timeout
    last_err: str = ""
    with httpx.Client(timeout=5.0, follow_redirects=True) as client:
        while time.monotonic() < deadline:
            try:
                resp = client.get(url)
                if resp.status_code < 500:
                    return
                last_err = f"HTTP {resp.status_code}"
            except httpx.HTTPError as exc:
                last_err = str(exc)
            time.sleep(interval)
    raise TimeoutError(f"Timed out waiting for {url} ({last_err})")


def read_arr_api_key(config_xml: Path) -> str:
    """Extract `<ApiKey>` from Radarr/Sonarr/Lidarr/Prowlarr `config.xml`."""
    tree = ET.parse(config_xml)
    root = tree.getroot()
    elem = root.find("ApiKey")
    if elem is None or not elem.text or not elem.text.strip():
        raise ValueError(f"Could not find <ApiKey> in {config_xml}")
    return elem.text.strip()


def read_sabnzbd_api_key(ini_path: Path) -> str:
    """Extract `api_key` from SABnzbd's `sabnzbd.ini`."""
    parser = configparser.RawConfigParser(strict=False)
    # SABnzbd may prepend a __version__ header line before [misc]
    raw = ini_path.read_text(encoding="utf-8", errors="ignore")
    lines = raw.splitlines()
    start_idx = 0
    for idx, line in enumerate(lines):
        if line.strip().startswith("["):
            start_idx = idx
            break
    parser.read_string("\n".join(lines[start_idx:]))
    key = parser.get("misc", "api_key", fallback="").strip()
    if not key:
        raise ValueError(f"Could not find api_key in {ini_path}")
    return key
