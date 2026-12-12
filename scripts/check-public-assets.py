#!/usr/bin/env python3
"""Check public JPEG/PNG metadata; --sanitize removes metadata without re-encoding.

Original bytes are backed up under the ignored .local-artifacts directory.
Color profiles and JPEG orientation are retained. No coordinates are printed.
"""
import argparse
import hashlib
import re
import struct
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JPEG_MARKER = re.compile(b"\xff+(?!\xff)")
UNSUPPORTED_PHOTOS = {".heic", ".heif", ".webp", ".avif", ".tif", ".tiff", ".gif", ".dng", ".arw", ".cr2", ".cr3", ".nef", ".jxl"}


def cleaner_for(name):
    path = Path(name)
    if any(part.startswith(".") for part in path.parts) or path.suffix.lower() in (".textclipping", ".pem", ".key", ".p12", ".pfx", ".xmp", ".aae"):
        raise ValueError("Local metadata or private file must not be published")
    if path.suffix.lower() in UNSUPPORTED_PHOTOS:
        raise ValueError("Export this photo as JPEG or PNG for metadata removal")
    return {".jpg": clean_jpeg, ".jpeg": clean_jpeg, ".png": clean_png}.get(path.suffix.lower())


def backup_original(name, data):
    digest = hashlib.sha256(data).hexdigest()
    backup = ROOT / ".local-artifacts" / "image-originals" / digest / Path(name).name
    backup.parent.mkdir(parents=True, exist_ok=True)
    if backup.exists() and backup.read_bytes() != data:
        raise ValueError(f"Conflicting original backup: {name}")
    if not backup.exists():
        replace_atomically(backup, data)


def replace_atomically(path, data):
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    scratch = ROOT / ".local-artifacts" / "tmp"
    scratch.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=scratch, prefix="metadata-", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
        temporary.chmod(mode)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def git(*args, data=None):
    return subprocess.check_output(["git", *args], cwd=ROOT, input=data)


def orientation(exif):
    tiff = exif[6:]
    if not exif.startswith(b"Exif\0\0") or len(tiff) < 8:
        return 1
    endian = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if not endian:
        return 1
    offset = struct.unpack_from(endian + "I", tiff, 4)[0]
    count = struct.unpack_from(endian + "H", tiff, offset)[0]
    for index in range(count):
        pos = offset + 2 + index * 12
        tag, kind, length = struct.unpack_from(endian + "HHI", tiff, pos)
        if tag == 274 and kind == 3 and length == 1:
            value = struct.unpack_from(endian + "H", tiff, pos + 8)[0]
            if value not in range(1, 9):
                raise ValueError("Invalid image orientation")
            return value
    return 1


def orientation_only(value):
    # A single TIFF orientation tag, with no EXIF/GPS pointers or thumbnail.
    return b"Exif\0\0II\x2a\0\x08\0\0\0\x01\0" + struct.pack("<HHIHHI", 274, 3, 1, value, 0, 0)


def clean_jpeg(data):
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("Invalid JPEG signature")
    output = bytearray(data[:2])
    pos = 2
    while pos < len(data):
        start = pos
        if data[pos] != 255:
            raise ValueError("Invalid JPEG marker")
        while pos < len(data) and data[pos] == 255:
            pos += 1
        marker = data[pos]
        pos += 1
        if marker == 0xD9:
            output.extend(data[start:pos])
            return bytes(output)  # Discard appended previews/secondary images.
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            output.extend(data[start:pos])
            continue
        size = int.from_bytes(data[pos:pos + 2], "big")
        end = pos + size
        if size < 2 or end > len(data):
            raise ValueError("Invalid JPEG segment size")
        payload = data[pos + 2:end]
        if marker == 0xE1 and payload.startswith(b"Exif\0\0"):
            value = orientation(payload)
            if value != 1:
                safe = orientation_only(value)
                output.extend(b"\xff\xe1" + struct.pack(">H", len(safe) + 2) + safe)
        elif not (0xE1 <= marker <= 0xEF or marker == 0xFE) or (
            marker == 0xE2 and payload.startswith(b"ICC_PROFILE\0")
        ) or (marker == 0xEE and payload.startswith(b"Adobe")):
            output.extend(data[start:end])
        pos = end
        if marker == 0xDA:
            # Copy compressed scan bytes, including escaped FF and restart markers.
            scan_start = pos
            while pos < len(data):
                match = JPEG_MARKER.search(data, pos)
                if not match:
                    raise ValueError("JPEG scan has no ending marker")
                boundary = match.start()
                marker_pos = match.end()
                if marker_pos >= len(data):
                    raise ValueError("Truncated JPEG scan")
                code = data[marker_pos]
                if code == 0 or 0xD0 <= code <= 0xD7:
                    pos = marker_pos + 1
                    continue
                output.extend(data[scan_start:boundary])
                pos = boundary
                break
    raise ValueError("JPEG has no end marker")


def clean_png(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG signature")
    output = bytearray(data[:8])
    pos = 8
    while pos + 12 <= len(data):
        size = int.from_bytes(data[pos:pos + 4], "big")
        kind = data[pos + 4:pos + 8]
        end = pos + size + 12
        if end > len(data):
            raise ValueError("Truncated PNG chunk")
        if kind == b"eXIf" and orientation(b"Exif\0\0" + data[pos + 8:end - 4]) != 1:
            raise ValueError("Export PNG upright before removing orientation metadata")
        if kind not in (b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"):
            output.extend(data[pos:end])
        pos = end
        if kind == b"IEND":
            return bytes(output)
    raise ValueError("PNG has no end chunk")


def check_worktree(sanitize=False):
    issues = 0
    checked = 0
    for path in sorted((ROOT / "public").rglob("*")):
        if path.is_symlink():
            print(f"Public symlink must be replaced by a normal file: {path.relative_to(ROOT)}")
            issues += 1
            continue
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        try:
            # Finder and photo-export sidecars belong with local originals.
            if sanitize and (path.name == ".DS_Store" or path.name.startswith("._") or path.suffix.lower() in (".textclipping", ".xmp", ".aae")):
                backup_original(relative, path.read_bytes())
                path.unlink()
                print(f"Moved local metadata out of public: {relative}")
                continue
            cleaner = cleaner_for(relative)
            if not cleaner:
                continue
            checked += 1
            data = path.read_bytes()
            clean = cleaner(data)
        except (ValueError, IndexError, struct.error) as error:
            print(f"Cannot check {relative}: {error}")
            issues += 1
            continue
        if clean == data:
            continue
        if not sanitize:
            print(f"Metadata or embedded preview needs removal: {relative}")
            issues += 1
            continue
        backup_original(relative, data)
        replace_atomically(path, clean)
        print(f"Sanitized metadata: {relative}")
    print(f"Checked {checked} JPEG/PNG files; {issues} issue(s).")
    return issues


def check_index(sanitize=False):
    """Use staged bytes, preserving any separate unstaged image edits."""
    issues = 0
    for entry in git("ls-files", "--stage", "-z").split(b"\0"):
        if not entry:
            continue
        metadata, raw_name = entry.split(b"\t", 1)
        mode, oid, stage = metadata.decode().split()
        name = os.fsdecode(raw_name)
        try:
            if name == '.local-artifacts' or name.startswith('.local-artifacts/'):
                raise ValueError("Local originals and backups must not be committed")
            if not name.startswith('public/'):
                continue
            if mode not in ("100644", "100755") or stage != "0":
                raise ValueError("Public entry is not a normal resolved file")
            cleaner = cleaner_for(name)
            if not cleaner:
                continue
            data = git("cat-file", "blob", oid)
            clean = cleaner(data)
            if clean == data:
                continue
            if not sanitize:
                raise ValueError("Staged image still contains metadata")
            backup_original(name, data)
            clean_oid = git("hash-object", "-w", "--stdin", data=clean).decode().strip()
            git("update-index", "--cacheinfo", mode, clean_oid, name)
            print(f"Sanitized staged image: {name}")
        except (ValueError, IndexError, struct.error) as error:
            print(f"Cannot commit {name}: {error}")
            issues += 1
    return issues


def check_push(updates):
    """Inspect every new commit, including an unsafe image fixed in a later one."""
    revisions = []
    excluded = []
    for line in updates.splitlines():
        _, local_oid, _, remote_oid = line.split()
        if set(local_oid) == {"0"}:  # A ref deletion sends no new image bytes.
            continue
        revisions.append(local_oid)
        if set(remote_oid) != {"0"}:
            exists = subprocess.run(["git", "cat-file", "-e", remote_oid], cwd=ROOT, capture_output=True)
            if exists.returncode == 0:
                excluded.append(remote_oid)
    if not revisions:
        return 0
    commits = git("rev-list", *revisions, "--not", *excluded, "--remotes").decode().splitlines()
    seen = set()
    issues = 0
    for commit in commits:
        for entry in git("ls-tree", "-r", "-z", commit).split(b"\0"):
            if not entry:
                continue
            metadata, raw_name = entry.split(b"\t", 1)
            mode, kind, oid = metadata.decode().split()
            name = os.fsdecode(raw_name)
            key = (mode, name, oid)
            if key in seen:
                continue
            seen.add(key)
            try:
                if name == '.local-artifacts' or name.startswith('.local-artifacts/'):
                    raise ValueError("Local originals and backups must not be pushed")
                if not name.startswith('public/'):
                    continue
                if kind != "blob" or mode not in ("100644", "100755"):
                    raise ValueError("Public entry is not a normal file")
                cleaner = cleaner_for(name)
                if cleaner:
                    data = git("cat-file", "blob", oid)
                    if cleaner(data) != data:
                        raise ValueError("Image metadata remains in an outgoing commit")
            except (ValueError, IndexError, struct.error) as error:
                print(f"Cannot push {commit[:12]} {name}: {error}")
                issues += 1
    if issues:
        print("Push stopped. Removing metadata in a later commit is insufficient; clean the unpublished history first.")
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sanitize", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--staged", action="store_true")
    mode.add_argument("--pre-push", action="store_true")
    args = parser.parse_args()
    if args.pre_push:
        return bool(check_push(sys.stdin.read()))
    issues = check_worktree(args.sanitize)
    if args.staged:
        issues += check_index(args.sanitize)
    return bool(issues)


if __name__ == "__main__":
    raise SystemExit(main())
