#!/usr/bin/env python3
"""Check public JPEG/PNG metadata; --sanitize removes metadata without re-encoding.

Original bytes are backed up under the ignored .local-artifacts directory.
Color profiles and JPEG orientation are retained. No coordinates are printed.
"""
import argparse
import hashlib
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JPEG_MARKER = re.compile(b"\xff+(?!\xff)")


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    issues = 0
    checked = 0
    for path in sorted((ROOT / "public").rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if path.name.startswith(".") or path.suffix.lower() in (".textclipping", ".pem", ".key", ".p12", ".pfx"):
            print(f"Unexpected public file: {relative}")
            issues += 1
            continue
        cleaner = {".jpg": clean_jpeg, ".jpeg": clean_jpeg, ".png": clean_png}.get(path.suffix.lower())
        if not cleaner:
            continue
        checked += 1
        data = path.read_bytes()
        try:
            clean = cleaner(data)
        except (ValueError, IndexError, struct.error) as error:
            print(f"Cannot check {relative}: {error}")
            issues += 1
            continue
        if clean == data:
            continue
        if not args.sanitize:
            print(f"Metadata or embedded preview needs removal: {relative}")
            issues += 1
            continue
        digest = hashlib.sha256(data).hexdigest()
        backup = ROOT / ".local-artifacts" / "image-originals" / digest / path.name
        backup.parent.mkdir(parents=True, exist_ok=True)
        if backup.exists() and backup.read_bytes() != data:
            raise ValueError(f"Conflicting original backup: {relative}")
        backup.write_bytes(data)
        path.write_bytes(clean)
        print(f"Sanitized metadata: {relative}")
    print(f"Checked {checked} JPEG/PNG files; {issues} issue(s).")
    return bool(issues)


if __name__ == "__main__":
    raise SystemExit(main())
