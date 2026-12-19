#!/usr/bin/env python3
"""Check index/*.yaml against RFC 0005 section 4 (format only; CI also install-checks).

    uv run --no-project --with pyyaml python scripts/check.py
"""

import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
RANGE = re.compile(r"^(?:(?:>=|<=|>|<|=)?\d+\.\d+\.\d+)(?: (?:>=|<=|>|<|=)?\d+\.\d+\.\d+)*$")
REQUIRED = ("id", "name", "publisher", "repository", "signing_identity", "versions")


def key(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split("."))


def check(path: pathlib.Path) -> list[str]:
    errors = []
    index = yaml.safe_load(path.read_text())
    where = path.name
    for field in REQUIRED:
        if field not in index:
            errors.append(f"{where}: missing {field}")
    if index.get("id") and path.stem != index["id"]:
        errors.append(f"{where}: file name must be {index['id']}.yaml")
    versions = index.get("versions") or []
    seen = [v.get("version", "") for v in versions]
    for v in versions:
        at = f"{where} {v.get('version')}"
        if not VERSION.match(str(v.get("version", ""))):
            errors.append(f"{at}: version must be X.Y.Z")
            continue
        if not str(v.get("url", "")).startswith("https://"):
            errors.append(f"{at}: url must be https")
        elif not v["url"].endswith(f"/{index.get('id')}-{v['version']}.tar.gz"):
            errors.append(f"{at}: url must name {index.get('id')}-{v['version']}.tar.gz")
        if not re.fullmatch(r"[0-9a-f]{64}", str(v.get("digest", ""))):
            errors.append(f"{at}: digest must be a sha-256 hex digest")
        if "library" in v and not RANGE.match(str(v["library"])):
            errors.append(f"{at}: library must be a range like '>=0.3.0' or '>=0.3.0 <0.7.0'")
    good = [s for s in seen if VERSION.match(str(s))]
    if good != sorted(good, key=key, reverse=True) or len(set(seen)) != len(seen):
        errors.append(f"{where}: versions must be unique and newest first")
    return errors


def main() -> int:
    errors = [e for p in sorted((ROOT / "index").glob("*.yaml")) for e in check(p)]
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    if not errors:
        print("ok: index is well formed")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
