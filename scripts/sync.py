#!/usr/bin/env python3
"""Refresh index/*.yaml from each integration's GitHub releases (RFC 0005 section 4).

For every release with a `{id}-{version}.tar.gz` asset and a SHA256SUMS asset, the
script downloads the archive, checks it against SHA256SUMS, and records url, digest,
publish date, and the manifest's `library` range. A version already in the index keeps
its curated fields; the manifest's `library`, when present, wins.

    uv run --no-project --with pyyaml python scripts/sync.py [index/dev.adversity.okta.yaml ...]

Set GITHUB_TOKEN to raise the API rate limit.
"""

import gzip
import hashlib
import io
import json
import os
import pathlib
import sys
import tarfile
import urllib.request

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIELDS = ("version", "url", "digest", "library", "published")


def get(url: str) -> bytes:
    headers = {"User-Agent": "fathom-integrations-sync"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return r.read()


def manifest_of(archive: bytes) -> dict:
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(archive))) as tar:
        member = next(m for m in tar.getmembers() if m.name.lstrip("./") == "manifest.yaml")
        return yaml.safe_load(tar.extractfile(member).read())


def version_key(version: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in version.split("."))


def sync(path: pathlib.Path) -> bool:
    index = yaml.safe_load(path.read_text())
    owner_repo = index["repository"].removeprefix("https://github.com/")
    known = {v["version"]: v for v in index.get("versions") or []}
    releases = json.loads(get(f"https://api.github.com/repos/{owner_repo}/releases?per_page=100"))
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        version = release["tag_name"].removeprefix("v")
        assets = {a["name"]: a["browser_download_url"] for a in release["assets"]}
        name = f"{index['id']}-{version}.tar.gz"
        if name not in assets or "SHA256SUMS" not in assets or version in known:
            continue
        sums = dict(
            reversed(line.split(None, 1)) for line in get(assets["SHA256SUMS"]).decode().splitlines() if line.strip()
        )
        archive = get(assets[name])
        digest = hashlib.sha256(archive).hexdigest()
        if sums.get(name, "").strip() != digest:
            print(f"skip {name}: digest {digest} does not match SHA256SUMS", file=sys.stderr)
            continue
        manifest = manifest_of(archive)
        if manifest.get("id") != index["id"] or str(manifest.get("version")) != version:
            print(f"skip {name}: manifest is {manifest.get('id')} {manifest.get('version')}", file=sys.stderr)
            continue
        entry = {"version": version, "url": assets[name], "digest": digest}
        if manifest.get("library"):
            entry["library"] = manifest["library"]
        entry["published"] = release["published_at"][:10]
        known[version] = entry
        print(f"add {index['id']} {version}")
    ordered = sorted(known.values(), key=lambda v: version_key(v["version"]), reverse=True)
    ordered = [{k: v[k] for k in FIELDS if k in v} for v in ordered]
    if ordered == index.get("versions"):
        return False
    index["versions"] = ordered
    path.write_text(yaml.safe_dump(index, sort_keys=False, width=200))
    return True


def main(argv: list[str]) -> int:
    paths = [pathlib.Path(p) for p in argv] or sorted((ROOT / "index").glob("*.yaml"))
    changed = [p.name for p in paths if sync(p)]
    print(f"changed: {', '.join(changed) or 'nothing'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
