#!/usr/bin/env python3
"""Flatten a legal Switch NSO0 (exefs/main) into the padded in-memory image
used by the GE Unicorn harnesses.

The expected image for Rhythm Paradise Groove build 03FF4A3B is 20 971 520
bytes (0x1400000) with SHA-256:

    6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5

Use ONLY the unmodified official main for that build. A HoopDX or otherwise
patched NSO has the same build-id bytes but a different text segment and
will not match.

This tool never writes the image to a repository path. Pass an output file
outside the checkout. Do not commit, upload or share the NSO or the image.

    python3 tools/nso_flatten.py /path/to/exefs/main -o /private/main.img

Requires the lz4 package (lz4.block).
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

EXPECTED_SIZE = 0x1400000
EXPECTED_SHA256 = "6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5"
EXPECTED_BUILD_PREFIX = bytes.fromhex("03FF4A3B")


def u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def flatten_nso(nso: bytes, out_size: int = EXPECTED_SIZE) -> bytes:
    if nso[:4] != b"NSO0":
        raise ValueError("not an NSO0 file (magic %r)" % nso[:4])
    flags = u32(nso, 0xC)
    image = bytearray(out_size)
    for index, (name, base, csize_off) in enumerate(
        (("text", 0x10, 0x60), ("rodata", 0x20, 0x64), ("data", 0x30, 0x68))
    ):
        file_off = u32(nso, base)
        mem_off = u32(nso, base + 4)
        size = u32(nso, base + 8)
        csize = u32(nso, csize_off)
        raw = nso[file_off:file_off + csize]
        if len(raw) != csize:
            raise ValueError("%s compressed range is truncated" % name)
        if flags & (1 << index):
            try:
                import lz4.block
            except ImportError as exc:
                raise SystemExit("lz4 is required: pip install lz4") from exc
            dec = lz4.block.decompress(raw, uncompressed_size=size)
        else:
            dec = raw[:size]
        if len(dec) != size:
            raise ValueError("%s decompressed to %d, expected %d" % (name, len(dec), size))
        if mem_off + size > out_size:
            raise ValueError("%s does not fit in a 0x%x image" % (name, out_size))
        image[mem_off:mem_off + size] = dec
    return bytes(image)


def build_id(nso: bytes) -> bytes:
    return nso[0x40:0x60]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("nso", type=Path, help="legal exefs/main (NSO0)")
    parser.add_argument("-o", "--output", type=Path, required=True, help="flat image path (private)")
    parser.add_argument("--size", type=lambda s: int(s, 0), default=EXPECTED_SIZE)
    parser.add_argument("--expect-sha256", default=EXPECTED_SHA256,
                        help="required SHA-256 of the flat image (empty to skip)")
    args = parser.parse_args()
    nso = args.nso.read_bytes()
    bid = build_id(nso)
    print("NSO %s  %d bytes  build-id %s" % (args.nso, len(nso), bid[:8].hex()))
    if not bid.startswith(EXPECTED_BUILD_PREFIX):
        print("warning: build-id does not start with 03FF4A3B; this is not the pinned Groove image",
              file=sys.stderr)
    image = flatten_nso(nso, args.size)
    digest = hashlib.sha256(image).hexdigest()
    print("flat %d bytes  sha256 %s" % (len(image), digest))
    if args.expect_sha256 and digest != args.expect_sha256.lower():
        print("SHA-256 mismatch: got %s expected %s" % (digest, args.expect_sha256), file=sys.stderr)
        print("A patched main (HoopDX, IPS, etc.) cannot be used as the research image.", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(image)
    print("wrote", args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
