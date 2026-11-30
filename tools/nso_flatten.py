#!/usr/bin/env python3
"""Flatten a legal Switch NSO0 (exefs/main) into the padded in-memory image
used by the GE Unicorn harnesses.

The expected image for Rhythm Paradise Groove build 03FF4A3B is the naive
LZ4 flatten of the unmodified retail NSO

    SHA-256 494c35e74dae893615980134f8be7673779f8d4b9eb9601e0f1b130d5ee1870e
    size    10 193 918 bytes

The flat image is 20 971 520 bytes (0x1400000) with SHA-256:

    87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722

Decompressed segment SHA-256 values (also stored in the NSO header):

    text   e3747650d8935d7de01237d23efdc44a914b0d7319f552f277fe7ad776aeeb2e  size 0xA66BF0
    rodata 869d787c002c229115fc0951b6bc182528a6588634deb9c15779f9af05cf2e14  size 0x2719E8 @ 0xA67000
    data   7ce4adb4b026d1ddfbd7becbb80d9274c8df61777598d3a67b4f17aedd5830fd  size 0x3CE310 @ 0xCD9000
    bss    0x1FDCF0 bytes starting at 0x10A7310 (zeros in the flat image)

A previously published image hash

    6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5

is the flatten of a different NSO (SHA-256 prefix 30d5f1ce, 8 620 384
bytes). That copy shares this build-id and has identical decompressed
.rodata and .data, but its .text is 0x410 bytes longer (0xA67000) and
differs in 0x429910-0x42B226 and in a cave in 0xA66BF0-0xA66DD0. It is
not the retail identity the harness now requires. SPR reader code in
0x4F2000-0x502000 is byte-identical between the two images.

Use ONLY the unmodified official main. Hash verification is mandatory
and fail-closed: a mismatch is not written.

    python3 tools/nso_flatten.py /path/to/exefs/main -o /private/main.img

This tool never writes the image to a repository path. Pass an output
file outside the checkout. Do not commit, upload or share the NSO or the
image. Requires the lz4 package (lz4.block).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

EXPECTED_SIZE = 0x1400000
EXPECTED_SHA256 = "87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722"
EXPECTED_BUILD_PREFIX = bytes.fromhex("03FF4A3B")
EXPECTED_NSO_SHA256 = "494c35e74dae893615980134f8be7673779f8d4b9eb9601e0f1b130d5ee1870e"
EXPECTED_NSO_SIZE = 10193918
EXPECTED_SEG_SHA256 = {
    "text": "e3747650d8935d7de01237d23efdc44a914b0d7319f552f277fe7ad776aeeb2e",
    "rodata": "869d787c002c229115fc0951b6bc182528a6588634deb9c15779f9af05cf2e14",
    "data": "7ce4adb4b026d1ddfbd7becbb80d9274c8df61777598d3a67b4f17aedd5830fd",
}
EXPECTED_SEG_SIZE = {"text": 0xA66BF0, "rodata": 0x2719E8, "data": 0x3CE310}
EXPECTED_SEG_MEM = {"text": 0x0, "rodata": 0xA67000, "data": 0xCD9000}
LEGACY_IMAGE_SHA256 = "6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5"


def u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def _decompress(raw: bytes, size: int) -> bytes:
    try:
        import lz4.block
    except ImportError as exc:
        raise SystemExit("lz4 is required: pip install lz4") from exc
    # Nintendo NSO blocks have no 4-byte size prefix. Passing
    # uncompressed_size tells python-lz4 to treat the whole buffer as
    # compressed data (documented behaviour since the 4.x API).
    return lz4.block.decompress(raw, uncompressed_size=size)


def inspect_nso(nso: bytes) -> dict:
    """Return a JSON-serialisable diagnosis of an NSO0 (hashes and sizes only)."""
    if len(nso) < 0x100 or nso[:4] != b"NSO0":
        raise ValueError("not an NSO0 file (magic %r)" % (nso[:4],))
    flags = u32(nso, 0xC)
    bss = u32(nso, 0x3C)
    bid = nso[0x40:0x60]
    report = {
        "nso_size": len(nso),
        "nso_sha256": hashlib.sha256(nso).hexdigest(),
        "flags": flags,
        "flags_hex": "0x%x" % flags,
        "build_id": bid.hex(),
        "bss": bss,
        "bss_hex": "0x%x" % bss,
        "segments": [],
        "errors": [],
    }
    segs = []
    for index, (name, base, csize_off) in enumerate(
        (("text", 0x10, 0x60), ("rodata", 0x20, 0x64), ("data", 0x30, 0x68))
    ):
        file_off = u32(nso, base)
        mem_off = u32(nso, base + 4)
        size = u32(nso, base + 8)
        csize = u32(nso, csize_off)
        compressed = bool(flags & (1 << index))
        hashed = bool(flags & (8 << index))
        want = nso[0xA0 + index * 32 : 0xC0 + index * 32]
        raw_len = csize if compressed else size
        raw = nso[file_off:file_off + raw_len]
        rec = {
            "name": name,
            "file_off": file_off,
            "file_off_hex": "0x%x" % file_off,
            "mem_off": mem_off,
            "mem_off_hex": "0x%x" % mem_off,
            "size": size,
            "size_hex": "0x%x" % size,
            "csize": csize,
            "csize_hex": "0x%x" % csize,
            "compressed": compressed,
            "header_hash_present": hashed,
            "header_sha256": want.hex() if hashed else None,
        }
        if len(raw) != raw_len:
            rec["error"] = "truncated (got %d, need %d)" % (len(raw), raw_len)
            report["errors"].append("%s truncated" % name)
            report["segments"].append(rec)
            continue
        rec["input_sha256"] = hashlib.sha256(raw).hexdigest()
        if compressed:
            try:
                dec = _decompress(raw, size)
            except Exception as exc:
                rec["error"] = "lz4 failed: %s" % exc
                report["errors"].append("%s lz4 failed" % name)
                report["segments"].append(rec)
                continue
        else:
            dec = raw[:size]
        if len(dec) != size:
            rec["error"] = "decompressed to %d, expected %d" % (len(dec), size)
            report["errors"].append("%s size mismatch" % name)
            report["segments"].append(rec)
            continue
        dec_sha = hashlib.sha256(dec).hexdigest()
        rec["decompressed_sha256"] = dec_sha
        rec["decompressed_size"] = len(dec)
        if hashed:
            rec["header_sha256_match"] = dec_sha == want.hex()
            if not rec["header_sha256_match"]:
                report["errors"].append("%s header SHA-256 mismatch" % name)
        exp_sha = EXPECTED_SEG_SHA256.get(name)
        exp_sz = EXPECTED_SEG_SIZE.get(name)
        exp_mem = EXPECTED_SEG_MEM.get(name)
        rec["matches_retail_decompressed"] = dec_sha == exp_sha
        rec["matches_retail_size"] = size == exp_sz
        rec["matches_retail_mem"] = mem_off == exp_mem
        rec["retail_decompressed_sha256"] = exp_sha
        rec["retail_size"] = exp_sz
        rec["retail_mem_off"] = exp_mem
        report["segments"].append(rec)
        segs.append((name, mem_off, size, dec))
    data_end = None
    for name, mem_off, size, _dec in segs:
        if name == "data":
            data_end = mem_off + size
    if data_end is not None:
        report["data_end_hex"] = "0x%x" % data_end
        report["bss_end_hex"] = "0x%x" % (data_end + bss)
    report["_segs"] = segs
    return report


def flatten_nso(nso: bytes, out_size: int = EXPECTED_SIZE) -> bytes:
    report = inspect_nso(nso)
    if report["errors"]:
        raise ValueError("; ".join(report["errors"]))
    image = bytearray(out_size)
    for name, mem_off, size, dec in report["_segs"]:
        if mem_off + size > out_size:
            raise ValueError("%s does not fit in a 0x%x image" % (name, out_size))
        image[mem_off:mem_off + size] = dec
    return bytes(image)


def format_diagnostics(nso: bytes, image: bytes | None = None) -> str:
    report = inspect_nso(nso)
    lines = [
        "NSO  %d bytes  sha256 %s" % (report["nso_size"], report["nso_sha256"]),
        "     flags %s  build-id %s  bss %s" % (
            report["flags_hex"], report["build_id"][:16], report["bss_hex"]),
        "     retail NSO is %d bytes sha256 %s" % (EXPECTED_NSO_SIZE, EXPECTED_NSO_SHA256),
    ]
    if report["nso_sha256"] == EXPECTED_NSO_SHA256:
        lines.append("     input matches pinned retail NSO")
    else:
        lines.append("     input is NOT the pinned retail NSO")
    for rec in report["segments"]:
        line = (
            "  %(name)s  mem %(mem_off_hex)s  size %(size_hex)s (%(size)d)  "
            "csize %(csize_hex)s  comp=%(compressed)s" % rec
        )
        lines.append(line)
        if rec.get("decompressed_sha256"):
            lines.append("    decompressed sha256 %s" % rec["decompressed_sha256"])
        if rec.get("header_sha256"):
            lines.append(
                "    header     sha256 %s  match=%s"
                % (rec["header_sha256"], rec.get("header_sha256_match"))
            )
        if rec.get("retail_decompressed_sha256"):
            lines.append(
                "    retail     sha256 %s  size=0x%x mem=0x%x  same=%s"
                % (
                    rec["retail_decompressed_sha256"],
                    rec["retail_size"],
                    rec["retail_mem_off"],
                    rec.get("matches_retail_decompressed")
                    and rec.get("matches_retail_size")
                    and rec.get("matches_retail_mem"),
                )
            )
        if rec.get("error"):
            lines.append("    ERROR %s" % rec["error"])
    if image is not None:
        digest = hashlib.sha256(image).hexdigest()
        lines.append("flat %d bytes  sha256 %s" % (len(image), digest))
        lines.append("     expected  %s" % EXPECTED_SHA256)
        if digest == EXPECTED_SHA256:
            lines.append("     image matches flatten(retail 494c35e7)")
        elif digest == LEGACY_IMAGE_SHA256:
            lines.append(
                "     image matches the LEGACY pin 6b2f77bf (flatten of NSO 30d5f1ce), "
                "not retail. That copy differs in .text at 0x429910-0x42B226 and "
                "0xA66BF0-0xA66DD0; .rodata and .data match retail."
            )
        else:
            lines.append("     image does not match the retail or legacy pin")
    return "\n".join(lines)


def build_id(nso: bytes) -> bytes:
    return nso[0x40:0x60]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("nso", type=Path, help="legal exefs/main (NSO0)")
    parser.add_argument("-o", "--output", type=Path, required=True, help="flat image path (private)")
    parser.add_argument("--size", type=lambda s: int(s, 0), default=EXPECTED_SIZE)
    parser.add_argument(
        "--expect-sha256",
        default=EXPECTED_SHA256,
        help="required SHA-256 of the flat image (mandatory; default is flatten of retail 494c35e7)",
    )
    parser.add_argument(
        "--json-diagnostics",
        action="store_true",
        help="also print the diagnostics record as JSON on stderr",
    )
    args = parser.parse_args()
    nso = args.nso.read_bytes()
    bid = build_id(nso) if len(nso) >= 0x60 and nso[:4] == b"NSO0" else b""
    if bid and not bid.startswith(EXPECTED_BUILD_PREFIX):
        print(
            "warning: build-id does not start with 03FF4A3B; this is not the pinned Groove image",
            file=sys.stderr,
        )
    try:
        report = inspect_nso(nso)
    except ValueError as exc:
        print("NSO %s: %s" % (args.nso, exc), file=sys.stderr)
        return 2

    image = None
    if not report["errors"]:
        try:
            image = flatten_nso(nso, args.size)
        except ValueError as exc:
            print("flatten failed: %s" % exc, file=sys.stderr)
            report["errors"].append(str(exc))

    print(format_diagnostics(nso, image))
    if args.json_diagnostics:
        slim = dict(report)
        slim.pop("_segs", None)
        print(json.dumps(slim, indent=2), file=sys.stderr)

    if report["errors"] or image is None:
        return 2

    digest = hashlib.sha256(image).hexdigest()
    expect = (args.expect_sha256 or "").strip().lower()
    if not expect:
        print(
            "SHA-256 verification is mandatory; refusing to skip the hash check.",
            file=sys.stderr,
        )
        return 2
    if digest != expect:
        print("SHA-256 mismatch: got %s expected %s" % (digest, expect), file=sys.stderr)
        if digest == LEGACY_IMAGE_SHA256 and expect == EXPECTED_SHA256:
            print(
                "This is flatten of NSO 30d5f1ce, not retail 494c35e7. "
                "Use the unmodified official exefs/main (10 193 918 bytes).",
                file=sys.stderr,
            )
        elif expect == LEGACY_IMAGE_SHA256 and digest == EXPECTED_SHA256:
            print(
                "This is the retail flatten (87e4650a). The old pin 6b2f77bf is no longer the harness identity.",
                file=sys.stderr,
            )
        else:
            print(
                "A patched main (HoopDX, IPS, etc.) cannot be used as the research image.",
                file=sys.stderr,
            )
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(image)
    print("wrote", args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
