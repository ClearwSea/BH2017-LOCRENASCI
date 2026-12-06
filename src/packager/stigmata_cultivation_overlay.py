"""Verify and replay a separately reviewed Stigmata Cultivation overlay.

The caller supplies the SHA-256 of the reviewed manifest as a trusted constant.
All targets and payloads are checked before the first target is changed.
"""
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

from .core import BuildError

MANIFEST_SHA256 = '87c07593998a050e32146a347ae74a43819c9e18c8193511bf65b3d012a89bc7'

_HASH = re.compile(r"[0-9a-f]{64}\Z")


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _relative(name, prefixes):
    if not isinstance(name, str) or not name or "\\" in name:
        raise BuildError("Invalid overlay path")
    path = PurePosixPath(name)
    if (path.is_absolute() or path.as_posix() != name or
            any(part in (".", "..") or ":" in part for part in path.parts) or
            not any(name.startswith(prefix) for prefix in prefixes)):
        raise BuildError("Invalid overlay path: " + name)
    return path


def _checked_file(root, relative):
    path = root.joinpath(*relative.parts)
    if not path.resolve().is_relative_to(root.resolve()):
        raise BuildError("Overlay path escapes root: " + str(relative))
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise BuildError("Linked overlay path: " + str(relative))
    if not path.is_file():
        raise BuildError("Missing overlay file: " + str(relative))
    return path


def plan(work, overlay, manifest_sha256):
    """Validate the pinned manifest and every preimage and payload, without writing."""
    work, overlay = Path(work), Path(overlay)
    if not isinstance(manifest_sha256, str) or not _HASH.fullmatch(manifest_sha256):
        raise BuildError("A reviewed overlay manifest SHA-256 is required")
    manifest_path = _checked_file(overlay, PurePosixPath("manifest.json"))
    raw = manifest_path.read_bytes()
    if _digest(raw) != manifest_sha256:
        raise BuildError("Unreviewed cultivation overlay manifest")
    manifest = json.loads(raw)
    if manifest.get("schema") != 1 or manifest.get("kind") != "bh2017-stigmata-cultivation-reviewed-overlay":
        raise BuildError("Unexpected cultivation overlay manifest")
    rows = manifest.get("files")
    if not isinstance(rows, list) or not rows or type(manifest.get("count")) is not int or manifest["count"] != len(rows):
        raise BuildError("Cultivation overlay count mismatch")
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise BuildError("Invalid cultivation overlay entry")
        name = row.get("path")
        relative = _relative(name, ("runtime/", "resources/"))
        if name in seen or name.endswith(("/portable-manifest.json", "/build-capabilities.json", "/server19_bulletin.py")):
            raise BuildError("Duplicate or prohibited overlay target: " + name)
        seen.add(name)
        payload = _relative(row.get("payload"), ("payload/",))
        before, after = row.get("before"), row.get("after")
        before_size, size = row.get("before_size"), row.get("size")
        if (not isinstance(before, str) or not _HASH.fullmatch(before) or
                not isinstance(after, str) or not _HASH.fullmatch(after) or
                type(before_size) is not int or before_size < 0 or
                type(size) is not int or size < 0):
            raise BuildError("Invalid overlay hash or size: " + name)
        if (row.get("before_sha256") != before or row.get("after_sha256") != after or
                row.get("after_size") != size):
            raise BuildError("Cultivation manifest aliases mismatch: " + name)
        target = _checked_file(work, relative)
        source = _checked_file(overlay, payload)
        original, data = target.read_bytes(), source.read_bytes()
        if len(original) != before_size or _digest(original) != before:
            raise BuildError("Cultivation overlay preimage mismatch: " + name)
        if len(data) != size or _digest(data) != after:
            raise BuildError("Cultivation overlay payload mismatch: " + name)
        result.append((target, data, name, after))
    return result


def apply(work, overlay, manifest_sha256):
    updates = plan(work, overlay, manifest_sha256)
    for target, data, name, expected in updates:
        target.write_bytes(data)
        if _digest(target.read_bytes()) != expected:
            raise BuildError("Cultivation overlay output mismatch: " + name)
    return {"files": len(updates), "content_manifest_sha256": manifest_sha256}
