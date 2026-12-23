import struct

from macho import trimmed


def library(surplus: int) -> bytes:
    """A minimal thin arm64 Mach-O: __LINKEDIT holds a signature followed by `surplus` bytes."""
    start, signature = 200, 48
    segment = struct.pack("<II16sQQQQIIII", 0x19, 72, b"__LINKEDIT", 0, 16384, start, signature + surplus, 1, 1, 0, 0)
    sign = struct.pack("<IIII", 0x1D, 16, start, signature)
    header = struct.pack("<IIIIIIII", 0xFEEDFACF, 0x0100000C, 0, 6, 2, len(segment) + len(sign), 0, 0)
    return (header + segment + sign).ljust(start, b"\0") + b"s" * signature + b"\0" * surplus


def test_bytes_after_the_signature_are_cut_off():
    fixed = trimmed(library(16))
    assert len(fixed) == len(library(0))
    assert fixed == library(0)
    assert trimmed(fixed) is None


def test_other_files_are_left_alone():
    assert trimmed(library(0)) is None
    assert trimmed(library(4096)) is None  # not padding: we do not know what it is
    assert trimmed(b"#!/bin/sh\n") is None
