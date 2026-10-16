"""
storage.py — byte-level file storage with two interchangeable backends:

  * GitHub  (production): a private GitHub repo used as a data store, via the
    Contents API with a fine-grained token. No Google Cloud, no card.
  * Local folder (development / fallback): ks_data/ next to the app.

The backend is chosen automatically: GitHub if GITHUB_TOKEN + GITHUB_REPO are
set in secrets/env, otherwise the local folder.
"""
import base64
import time
from pathlib import Path

import config

API = "https://api.github.com"


def _use_github() -> bool:
    import os
    if os.environ.get("KS_FORCE_LOCAL") == "1":      # convert_historical.py --local
        return False
    return bool(config.get_secret("GITHUB_TOKEN") and config.get_secret("GITHUB_REPO"))


def backend_name() -> str:
    return "GitHub" if _use_github() else "Local folder"


# ── GitHub ────────────────────────────────────────────────────────────────────
def _gh_headers(raw=False):
    h = {"Authorization": f"token {config.get_secret('GITHUB_TOKEN')}",
         "X-GitHub-Api-Version": "2022-11-28"}
    h["Accept"] = "application/vnd.github.raw+json" if raw else "application/vnd.github+json"
    return h


def _gh_url(path):
    return f"{API}/repos/{config.get_secret('GITHUB_REPO')}/contents/{path}"


def _branch():
    return config.get_secret("GITHUB_BRANCH", "main") or "main"


def _gh_request(method, url, retries=3, **kw):
    import requests
    last = None
    for attempt in range(retries):
        try:
            r = requests.request(method, url, timeout=180, **kw)
            if r.status_code >= 500:
                last = r
                time.sleep(1.5 * (attempt + 1))
                continue
            return r
        except requests.exceptions.RequestException as e:   # network blip
            last = e
            time.sleep(1.5 * (attempt + 1))
    if isinstance(last, Exception):
        raise last
    return last


def _gh_sha(path):
    r = _gh_request("GET", _gh_url(path), headers=_gh_headers(), params={"ref": _branch()})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json().get("sha")


# ── public API ────────────────────────────────────────────────────────────────
def read(path: str):
    """bytes, or None if the file doesn't exist."""
    if _use_github():
        r = _gh_request("GET", _gh_url(path), headers=_gh_headers(raw=True),
                        params={"ref": _branch()})
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.content
    p = config.LOCAL_DATA_DIR / path
    return p.read_bytes() if p.exists() else None


def write(path: str, data: bytes, message: str = "update"):
    if _use_github():
        for _ in range(3):
            body = {"message": message, "branch": _branch(),
                    "content": base64.b64encode(data).decode("ascii")}
            sha = _gh_sha(path)
            if sha:
                body["sha"] = sha
            r = _gh_request("PUT", _gh_url(path), headers=_gh_headers(), json=body)
            if r.status_code == 409:       # sha moved under us — refetch and retry
                time.sleep(1)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"GitHub write failed for {path}: {r.status_code} {r.text[:200]}")
            return
        raise RuntimeError(f"GitHub write conflict for {path}")
    p = config.LOCAL_DATA_DIR / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def list_dir(prefix: str):
    """File names directly inside a folder (empty list if the folder is missing)."""
    if _use_github():
        r = _gh_request("GET", _gh_url(prefix.rstrip("/")), headers=_gh_headers(),
                        params={"ref": _branch()})
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return sorted(x["name"] for x in r.json() if x.get("type") == "file")
    d = config.LOCAL_DATA_DIR / prefix
    return sorted(p.name for p in d.iterdir() if p.is_file()) if d.exists() else []


def delete(path: str, message: str = "prune"):
    if _use_github():
        sha = _gh_sha(path)
        if not sha:
            return
        r = _gh_request("DELETE", _gh_url(path), headers=_gh_headers(),
                        json={"message": message, "sha": sha, "branch": _branch()})
        r.raise_for_status()
        return
    p = config.LOCAL_DATA_DIR / path
    if p.exists():
        p.unlink()
