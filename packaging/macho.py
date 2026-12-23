"""Repair Mach-O libraries that Apple's `install_name_tool` refuses, so PyInstaller can bundle them.

Some libraries in the OpenVINO wheels for macOS (TBB and hwloc) have a `__LINKEDIT` segment that goes on for a few
bytes after the code signature, its last item. `install_name_tool`, which PyInstaller runs on every library, then
fails with "link edit information does not fill the __LINKEDIT segment". Cutting those bytes off fixes it.
"""
import os
import struct
import subprocess
from pathlib import Path

_MAGIC_64 = 0xFEEDFACF  # thin little-endian 64-bit, which is what the arm64 wheels hold
_SEGMENT_64, _CODE_SIGNATURE = 0x19, 0x1D
_HEADER = 32
_MAX_SURPLUS = 64  # more than alignment padding would be something else: leave it alone


def trimmed(data: bytes) -> bytes | None:
    """The library with `__LINKEDIT` ending where its signature ends, or None when there is nothing to repair."""
    if len(data) < _HEADER or struct.unpack_from("<I", data)[0] != _MAGIC_64:
        return None
    offset, segment, signed_to = _HEADER, None, None
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        command, size = struct.unpack_from("<II", data, offset)
        if command == _SEGMENT_64 and data[offset + 8:offset + 24].rstrip(b"\0") == b"__LINKEDIT":
            segment = offset
        elif command == _CODE_SIGNATURE:
            signed_to = sum(struct.unpack_from("<II", data, offset + 8))
        offset += size
    if segment is None or signed_to is None:
        return None
    start, length = struct.unpack_from("<QQ", data, segment + 40)
    surplus = start + length - signed_to
    if not 0 < surplus <= _MAX_SURPLUS or start + length != len(data):
        return None
    out = bytearray(data[:signed_to])
    struct.pack_into("<Q", out, segment + 48, signed_to - start)  # the segment's size in the file
    return bytes(out)


def repair(folder: Path) -> list[str]:
    """Repair every library under `folder` and sign it again (macOS only); returns the names of those changed."""
    changed = []
    for path in sorted(folder.rglob("*")):
        if path.suffix not in (".dylib", ".so") or path.is_symlink() or not path.is_file():
            continue
        fixed = trimmed(path.read_bytes())
        if fixed is None:
            continue
        # A new file rather than writing into the old one: uv may have hard-linked it from its cache.
        copy = path.with_name(path.name + ".tmp")
        copy.write_bytes(fixed)
        copy.chmod(path.stat().st_mode)
        os.replace(copy, path)
        subprocess.run(["codesign", "--force", "--sign", "-", str(path)], check=True)
        changed.append(path.name)
    return changed
