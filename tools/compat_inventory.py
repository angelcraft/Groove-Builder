#!/usr/bin/env python3
"""Read-only compatibility inventory for a COPY of the user's SD (never run against the console, never writes there).

Usage: python tools/compat_inventory.py <copy-of-sd-root> [out.json]

Outputs (no file contents, only paths/sizes/SHA-256/offsets):
  - every file under atmosphere/contents/0100D9F01D474000/, atmosphere/exefs_patches/, groove/, Orochi/
  - for each .ips whose name is the 03FF4A3B build id: patched ranges (main offsets = IPS offset - 0x100, Atmosphere
    NSO header convention) and overlaps with every address this engine hooks or patches
  - which subsdk slots are occupied
Binaries are never copied or published by this tool."""
import hashlib, json, os, re, stat, struct, sys
from pathlib import Path

TITLE = "0100D9F01D474000"
BUILD = "03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8"
# (name, main offset, bytes touched). Trampolines overwrite the first instruction(s); 16 bytes is a safe envelope.
ENGINE_SITES = [
    ("HT2Ctor", 0x428D70), ("HT2Worker", 0x428EF0), ("HT2Dtor", 0x4290F0),
    ("R21Ctor", 0x4202C0), ("R21Worker", 0x420720), ("R21Dtor", 0x4207F0),
    ("tw:seq0", 0x2AB5F0), ("tw:seq1", 0x2ABA50), ("tw:seq2", 0x2ABEB0), ("tw:seq3", 0x2AC310), ("tw:seq4", 0x2AC750),
    ("tw:ht2", 0x4291A0), ("tw:ht2-2978", 0x4291D0), ("tw:ht2-2990", 0x429200), ("tw:ht2-29b0", 0x429230), ("tw:ht2-2c78", 0x429260),
    ("tw:r21", 0x420C40), ("tw:r21-2978", 0x420C70), ("tw:r21-2990", 0x420CA0), ("tw:r21-29b0", 0x420CD0), ("tw:r21-3548", 0x420D00),
    ("tw:~SceneMgr", 0x509640), ("H-B2 destroyPending", 0x5096F0),
    ("v0:MapInit", 0x1CD9A0), ("v0:MapDtor", 0x1CE200), ("v0:Confirm", 0x1D2CC0), ("v0:MapCell", 0x1CBCA0),
    ("v0:Reverse", 0x1CD4E0), ("v0:CellState", 0x1CC420), ("v0:SaveState", 0x3F70), ("v0:Launch", 0x1D3130),
    ("v0:BeginPlay", 0x48B0), ("v0:CampaignA", 0x4A30), ("v0:CampaignB", 0x4A70), ("v0:SetSel", 0x4890),
    ("v0:GetSel", 0x4860), ("v0:InitGameplay", 0x137050), ("v0:Commit", 0x1D39D0), ("v0:MapReturn", 0x1D38A0),
    ("v0:WriteSave", 0x3D60), ("v0:PerfectCtor", 0x2064A0), ("v0:PerfectSite(BL)", 0x206A54),
    ("ringTypeEntry", 0x216530), ("GetMessage", 0x4EFE80), ("cachedName", 0x2BD0), ("stashName", 0x206D00),
    ("prologueCtor", 0x206DE0), ("mapInfo", 0x1D0130), ("loadComplete", 0x504720), ("layoutBake", 0x4F40A0),
    ("mulColor", 0x4F3480),
]
ENVELOPE = 16

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
    return h.hexdigest()

def walk(root, rel):
    base = os.path.join(root, rel); out = []
    if not os.path.isdir(base): return out
    for d, ds, fs in os.walk(base):
        for n in ds + fs:
            if os.path.islink(os.path.join(d, n)):
                raise ValueError("link rejected in the SD copy: " + os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/"))
        for n in sorted(fs):
            p = os.path.join(d, n)
            if not stat.S_ISREG(os.lstat(p).st_mode): raise ValueError("not a regular file: " + os.path.relpath(p, root).replace(os.sep, "/"))
            out.append({"path": os.path.relpath(p, root).replace(os.sep, "/"), "bytes": os.path.getsize(p), "sha256": sha(p)})
    return sorted(out, key=lambda e: e["path"])

def ips_ranges(data):
    """IPS / IPS32 records -> [(offset, length)]. Raises on malformed input."""
    if data.startswith(b"IPS32"): pos, w, eof = 5, 4, b"EEOF"
    elif data.startswith(b"PATCH"): pos, w, eof = 5, 3, b"EOF"
    else: raise ValueError("not an IPS/IPS32 file")
    out = []
    while True:
        if data[pos:pos + len(eof)] == eof:
            if len(data)!=pos+len(eof):raise ValueError("IPS resizing/trailing bytes require review")
            break
        if pos + w + 2 > len(data): raise ValueError("truncated record")
        off = int.from_bytes(data[pos:pos + w], "big"); pos += w
        size = int.from_bytes(data[pos:pos + 2], "big"); pos += 2
        if size == 0:   # RLE
            if pos+3>len(data):raise ValueError("truncated RLE")
            size = int.from_bytes(data[pos:pos + 2], "big"); pos += 3
            if not size:raise ValueError("zero-length RLE")
        else: pos += size
        out.append((off, size))
    return out

def overlaps(ranges):
    hits = []
    for off, size in ranges:
        lo, hi = off - 0x100, off - 0x100 + size
        for name, site in ENGINE_SITES:
            if lo < site + ENVELOPE and site < hi: hits.append({"site": name, "site_off": hex(site), "ips_main_range": [hex(lo), hex(hi)]})
    return hits

def main(root, out=None):
    source = Path(root).resolve(strict=True)
    if not source.is_dir():raise ValueError("Expected a local copy of the SD directory")
    if out and Path(out).resolve().is_relative_to(source):
        raise ValueError("Write the report outside the SD copy")
    if not (source / f"atmosphere/contents/{TITLE}/exefs").is_dir():
        raise ValueError(f"Incomplete copy: atmosphere/contents/{TITLE}/exefs missing")
    rep = {"tool": "groove compat_inventory/1", "read_only_copy": "local copy (path omitted)", "verified_on_hardware": False,
           "note": "inventory only; tools/compat_analyze.py extracts module hooks", "files": {}}
    for rel in (f"atmosphere/contents/{TITLE}", "atmosphere/exefs_patches", "groove", "groove-diag", "Orochi"):
        rep["files"][rel] = walk(root, rel)
    exefs = os.path.join(root, f"atmosphere/contents/{TITLE}/exefs")
    rep["exefs_slots"] = sorted(os.listdir(exefs)) if os.path.isdir(exefs) else []
    rep["ips"] = []
    for e in rep["files"]["atmosphere/exefs_patches"]:
        n = os.path.basename(e["path"]).upper()
        if not n.endswith(".IPS"): continue
        stem = n[:-4]
        item = {"path": e["path"], "build_match": bool(re.fullmatch(r"[0-9A-F]{40,64}", stem)) and stem.rstrip("0") == BUILD.rstrip("0")}
        try:
            rngs = ips_ranges(open(os.path.join(root, e["path"]), "rb").read())
            item["records"] = [[hex(o - 0x100), s] for o, s in rngs]; item["overlaps_engine_sites"] = overlaps(rngs) if item["build_match"] else []
        except ValueError as x: item["error"] = str(x)
        rep["ips"].append(item)
    txt = json.dumps(rep, indent=1)
    if out:
        with open(out, "x") as stream: stream.write(txt)
    else: print(txt)
    return rep

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
