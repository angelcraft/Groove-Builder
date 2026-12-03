#!/usr/bin/env python3
"""Groove Engine compatibility analysis of a LOCAL COPY of the user's SD (read-only, offline).

    python tools/compat_analyze.py <copia-SD> --out <carpeta-nueva-fuera-de-la-copia> [--reference-main <main original>]

Never connects to a Switch, never writes inside the copy, never copies module bytes into the report.
Outputs <out>/compat_report.json (sanitized: relative paths, sizes, SHA-256, build IDs, offsets, module names,
mod path strings) and <out>/compat_report.md (conflict table with severity).
Everything it says is static analysis: "verified" fields stay False until hardware evidence exists.
Requires Python >= 3.9; no third-party packages (pure-Python LZ4 block decoder)."""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat, struct, sys
from pathlib import Path

TOOL = "groove compat_analyze/2"
TITLE = "0100D9F01D474000"
BUILD_ID = "03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8"   # 20-byte GNU build id of main 03FF4A3B
MAIN_TEXT_END = 0xA67000                             # main .text size (segment 0)
MAIN_IMAGE_END = 0x1300000
ENVELOPE = 16                                        # bytes a Hakkun trampoline may overwrite (B or LDR/BR/.quad)
MAX_FILE = 128 << 20
MAX_FILES = 20000

# ----------------------------------------------------------------------------------------------- engine sites
# kind: hook = we install a trampoline there; patch = we rewrite one instruction; call = we call it;
#       behav = behaviour we depend on (other module changing it changes our decisions); data = we read/patch data.
# words = first two instruction words of the ORIGINAL main (same data as engine/src/sigs.hpp, already public).
def S(name, off, cat, kind, w0=None, w1=None, size=ENVELOPE):
    return {"name": name, "off": off, "cat": cat, "kind": kind, "words": (w0, w1) if w0 is not None else None, "size": size}
ENGINE_SITES = [
    S("HT2Ctor", 0x428D70, "HT2/HT3", "hook", 0xA9BC7BFD, 0xF9000BF7), S("HT2Worker", 0x428EF0, "HT2/HT3", "hook", 0xA9BD7BFD, 0xA90157F6),
    S("HT2Dtor", 0x4290F0, "destructor", "hook", 0xA9BE7BFD, 0xF9000BF3),
    S("R21Ctor", 0x4202C0, "Custom Remix host", "hook", 0xA9BC7BFD, 0xF9000BF7), S("R21Worker", 0x420720, "Custom Remix host", "hook", 0xA9BD7BFD, 0xF9000BF5),
    S("R21Dtor", 0x4207F0, "destructor", "hook", 0xA9BD7BFD, 0xF9000BF5),
    S("destroyPending (H-B2)", 0x5096F0, "B2 boundary", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("destroyPending caller (LR 0x50A060)", 0x50A05C, "B2 boundary", "behav", size=4),
    S("~SceneMgr", 0x509640, "tripwire", "hook", 0xA9BE7BFD, 0xF9000BF3),
    S("seqDel0", 0x2AB5F0, "tripwire", "hook", 0xA9BE7BFD, 0xF9000BF3), S("seqDel1", 0x2ABA50, "tripwire", "hook", 0xA9BE7BFD, 0xF9000BF3),
    S("seqDel2", 0x2ABEB0, "tripwire", "hook", 0xA9BE7BFD, 0xF9000BF3), S("seqDel3", 0x2AC310, "tripwire", "hook", 0xA9BE7BFD, 0xF9000BF3),
    S("seqDel4", 0x2AC750, "tripwire", "hook", 0xA9BE7BFD, 0xF9000BF3),
    S("ht2Deleting", 0x4291A0, "tripwire", "hook", 0xA9BE7BFD, 0xF9000BF3), S("ht2Thunk2978", 0x4291D0, "tripwire", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("ht2Thunk2990", 0x429200, "tripwire", "hook", 0xA9BE7BFD, 0xA9014FF4), S("ht2Thunk29B0", 0x429230, "tripwire", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("ht2Thunk2C78", 0x429260, "tripwire", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("r21Deleting", 0x420C40, "tripwire", "hook", 0xA9BE7BFD, 0xF9000BF3), S("r21Thunk2978", 0x420C70, "tripwire", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("r21Thunk2990", 0x420CA0, "tripwire", "hook", 0xA9BE7BFD, 0xA9014FF4), S("r21Thunk29B0", 0x420CD0, "tripwire", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("r21Thunk3548", 0x420D00, "tripwire", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("signal", 0x4DFC70, "B2 boundary", "call", 0x91002000, 0x141618FF), S("join", 0x4DFB60, "B2 boundary", "call", 0xF940E408, 0xB40001C8),
    S("mapInit", 0x1CD9A0, "Custom Remix slots", "hook", 0xD10203FF, 0xA9027BFD), S("mapDtor", 0x1CE200, "Custom Remix slots", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("confirm", 0x1D2CC0, "Custom Remix slots", "hook", 0xA9BB7BFD, 0xF9000BF9), S("mapCell", 0x1CBCA0, "Custom Remix slots", "hook", 0x69412408, 0xD0005E6B),
    S("reverse", 0x1CD4E0, "Custom Remix slots", "hook", 0xD10183FF, 0xA9027BFD), S("cellState", 0x1CC420, "Custom Remix slots", "hook", 0xA9BF7BFD, 0x910003FD),
    S("saveState", 0x3F70, "Custom Remix slots", "hook", 0x7100083F, 0x54000140), S("launch", 0x1D3130, "Custom Remix slots", "hook", 0xD101C3FF, 0xA9027BFD),
    S("beginPlay", 0x48B0, "Custom Remix slots", "hook", 0x8B21C408, 0x7100043F), S("campaignA", 0x4A30, "Custom Remix slots", "hook", 0x396ECC08, 0x71018D1F),
    S("campaignB", 0x4A70, "Custom Remix slots", "hook", 0x396ED008, 0x71018D1F), S("setSel", 0x4890, "Custom Remix slots", "hook", 0x8B21C008, 0x392E6102),
    S("getSel", 0x4860, "Custom Remix slots", "hook", 0x8B21C008, 0x39EE6109),
    S("initGameplay", 0x137050, "InitGameplay", "hook", 0xA9BD7BFD, 0xF9000BF5),
    S("commit", 0x1D39D0, "Custom Remix slots", "hook", 0xA9BC7BFD, 0xA9015FF8), S("mapReturn", 0x1D38A0, "Custom Remix slots", "hook", 0xA9BD7BFD, 0xF9000BF5),
    S("writeSave", 0x3D60, "Custom Remix slots", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("perfectSite (BL)", 0x206A54, "Custom Remix slots", "patch", 0x97F7F09B, 0xF95D52A8, size=4),
    S("perfectCtor", 0x2064A0, "Custom Remix slots", "hook", 0xD101C3FF, 0xA9017BFD), S("perfectTarget", 0x2CC0, "Custom Remix slots", "call", 0xA9BF7BFD, 0x910003FD),
    S("setNextScene (scene request)", 0x509570, "scene request / retry", "call", 0xB9001801, 0xF9001002),
    S("native Retry handler", 0x133024, "scene request / retry", "behav", 0x90007BB4, 0x9117C294),
    S("GetMessage (title hook)", 0x4EFE80, "cosmetic/title", "hook", 0xA9BD7BFD, 0xF9000BF5),
    S("ringTypeEntry", 0x216530, "cosmetic/HT3 bg", "hook", 0xF0005C08, 0x52800309),
    S("cachedName", 0x2BD0, "cosmetic/title", "hook", 0x7100081F, 0x54000220), S("stashName", 0x206D00, "cosmetic/title", "hook", 0xA9BE7BFD, 0xA9014FF4),
    S("prologueCtor", 0x206DE0, "cosmetic/title", "hook", 0xA9BC7BFD, 0xA9015FF8), S("mapInfo", 0x1D0130, "cosmetic/map panel", "hook", 0xA9BB7BFD, 0xA90167FA),
    S("loadComplete", 0x504720, "cosmetic", "hook", 0xA9BE7BFD, 0xA9014FF4), S("layoutBake", 0x4F40A0, "cosmetic", "hook", 0xA9BB7BFD, 0xF9000BF9),
    S("mulColor", 0x4F3480, "cosmetic", "hook", 0xA9BD7BFD, 0xF9000BF5),
    # data the engine reads (static patches here change our decisions)
    S("kGrid world0 col9 rows0-1 (Custom Remix A/B cells)", 0xAE07B8 + 9 * 0x28, "Custom Remix slots", "data", size=16),
    S("kGrid world1 col9 (legacy IPS cells)", 0xAE07B8 + 0x1E0 + 9 * 0x28, "legacy", "data", size=40),
    S("kGrid (rest of 3x12x5 grid)", 0xAE07B8, "Custom Remix slots", "data", size=0x5A0),
    S("HT2 thread vtable", 0xD4D450, "HT2/HT3", "data", size=8), S("R21 thread vtable", 0xD4D030, "Custom Remix host", "data", size=8),
    S("R21 scene names", 0xD4CF70, "Custom Remix host", "data", size=24 * 8),
]
CRITICAL_CATS = {"HT2/HT3", "Custom Remix host", "B2 boundary", "destructor", "tripwire", "Custom Remix slots", "InitGameplay", "scene request / retry"}
OUR_MOUNT = "ht3sd"
OUR_SD_ROOTS = ("groove/", "groove-diag/")

# ----------------------------------------------------------------------------------------------- known third parties
# Orochi (iestyn129/Orochi, MIT, no binary releases): active hook sets per public commit (offsets only).
OROCHI_VERSIONS = [
    ("dd58f3f", "2026-11-03", {0x50CBA0, 0x509E10, 0x4EFE80, 0x416220}, ["_ZN12StageFactory6createEjyjjjjj"]),
    ("abbd95f", "2026-08-11", {0x50CBA0, 0x509E10, 0x4EFE80, 0x416220, 0x4169C0}, ["_ZN12StageFactory6createEjyjjjjj"]),
    ("f8c4bc8", "2026-08-09", {0x50CBA0, 0x509E10, 0x4EFE80, 0x416220, 0x1434E0, 0x158A00, 0x161D40, 0x1A9920, 0x1D8B60, 0x216530,
                               0x224790, 0x4169C0, 0x416DF4, 0x418020, 0x418500, 0x418AE0, 0x4194D0, 0x41A020, 0x41B8F0, 0x41DCE0,
                               0x41E770, 0x41F050, 0x41F084}, ["_ZN12StageFactory6createEjyjjjjj"]),
    ("ee11c56", "2026-08-08", {0x50CBA0, 0x509E10, 0x4EFE80, 0x1434E0, 0x158A00, 0x161D40, 0x1A9920, 0x1D8B60, 0x216530, 0x224790,
                               0x416DF4, 0x418020, 0x418500, 0x418AE0, 0x4194D0, 0x41A020, 0x41B8F0, 0x41DCE0, 0x41E770, 0x41F050,
                               0x41F084}, ["_ZN12StageFactory6createEjyjjjjj"]),
    ("ddf2c47", "2026-07-30", {0x50CBA0, 0x509E10, 0x4EFE80, 0x418020, 0x418500, 0x418AE0, 0x4194D0, 0x41A020, 0x41B8F0, 0x41DCE0,
                               0x41E770}, ["_ZN12StageFactory6createEjyjjjjj", "_ZN5Graph7startupEPKc17FilePartitionTypePv"]),
    ("2783897", "2026-07-17", {0x50CBA0, 0x509E10, 0x418020, 0x418500, 0x418AE0, 0x4194D0, 0x41A020, 0x41B8F0, 0x41DCE0, 0x41E770}, []),
    ("fe8cb01", "2026-07-11", {0x50CBA0, 0x509E10, 0x41757C, 0x417580, 0x4179C0, 0x418020, 0x418500, 0x418AE0, 0x4194D0, 0x41A020,
                               0x41B8F0, 0x41DCE0, 0x41E770, 0x41F1A0, 0x41F1A4}, []),
    ("84bfcec", "2026-07-10", {0x50CBA0, 0x509E10}, []),
]
OROCHI_STRINGS = ("Orochi", "=== Orochi Initialised! ===")
# Functions the engine CALLS (sigs.hpp hookSite=false + cuefns.hpp). A foreign hook there is accepted by the engine
# ("calling it is fine") and our calls then run through that hook. Kept in sync with the headers by the tests.
ENGINE_CALLS = {0x2CC0: "perfectTarget", 0x4860: "selRead", 0x12A980: "setInputEnabled", 0x130500: "exitToMenu",
    0x136600: "sceneSetup", 0x1366E0: "fadeScreen", 0x137050: "initGameplay", 0x137140: "finishGameplaySession",
    0x137990: "latency", 0x137B50: "setSwing", 0x137B60: "setSwing2", 0x138B10: "initSm", 0x138CD0: "endGameplay",
    0x138CE0: "startGameplay", 0x138D20: "unk138D20", 0x138D40: "toResults", 0x138F80: "enablePause",
    0x138FC0: "disablePause", 0x139070: "prepareSm", 0x1390E0: "setComment", 0x139140: "playBgm",
    0x139250: "waitAudioReady", 0x1398B0: "waitReady", 0x15A560: "cue:BRUSH", 0x15AB00: "cue:BRUSH",
    0x15AF40: "cue:BRUSH", 0x15B2E0: "cue:BRUSH", 0x1601D0: "cue:CARS", 0x1608F0: "cue:CARS",
    0x178880: "cue:COOKING", 0x178DC0: "cue:COOKING", 0x17BFC0: "cue:CRAB", 0x17D0D0: "cue:CRAB",
    0x181210: "cue:DANCER", 0x181C70: "cue:DANCER", 0x182460: "cue:DANCER", 0x18D3F0: "cue:FLYDISC",
    0x1AB410: "cue:HAMMER", 0x1ABCB0: "cue:HAMMER", 0x1AF800: "cue:HUNGRY", 0x1B1FC0: "cue:HURDLE",
    0x1B24D0: "cue:HURDLE", 0x1B54C0: "cue:INSECT", 0x1B5A60: "cue:INSECT", 0x1B60F0: "cue:INSECT",
    0x1B8DB0: "cue:KAERU", 0x1B8F70: "cue:KAERU", 0x1DB630: "cue:MOON", 0x204970: "cue:PARASOL",
    0x205030: "cue:PARASOL", 0x209B80: "cue:PUMPUP", 0x20A170: "cue:PUMPUP", 0x20BF90: "cue:PUTILABO",
    0x20C190: "cue:PUTILABO", 0x217960: "hoop", 0x222FA0: "cue:ROLLING", 0x223350: "cue:ROLLING",
    0x223800: "cue:ROLLING", 0x22AD50: "cue:SAMURAI", 0x22AFF0: "cue:SAMURAI", 0x246760: "cue:SOCCER",
    0x246B80: "cue:SOCCER", 0x246FF0: "cue:SOCCER", 0x248B70: "cue:SOFTCATCH", 0x255100: "cue:TALK",
    0x27DBA0: "cue:THUNDER", 0x27E130: "cue:THUNDER", 0x27E6C0: "cue:THUNDER", 0x27EC00: "cue:THUNDER",
    0x2A9700: "cue:WIPER", 0x2A9900: "cue:WIPER", 0x2A9B00: "cue:WIPER", 0x2AA2F0: "cue:WIPER",
    0x2AA4F0: "cue:WIPER", 0x2AA6F0: "cue:WIPER", 0x3B86F0: "switchK0", 0x3B8770: "switchK1", 0x3BE7D0: "switchK2",
    0x4212A0: "r21Tramp", 0x4291A0: "deletingDtor", 0x429290: "pmfTramp", 0x42B2E0: "stars", 0x4D7B40: "switchCut",
    0x4D9DC0: "queuePreload", 0x4D9E10: "setTransLen", 0x4D9EA0: "getScenePtr", 0x4D9EC0: "waitSlotLoaded",
    0x4DAA70: "getScene", 0x4DAE70: "setFlag3535", 0x4DAE80: "setRingMask", 0x4DFB60: "join", 0x4DFC70: "signal",
    0x4E02F0: "gameNew", 0x4F8260: "playAnim", 0x509570: "setNextScene", 0x514A90: "threadCtor", 0x514D70: "wait",
    0x514DD0: "stop", 0x514FB0: "push", 0x514FD0: "pop", 0x514FF0: "restore", 0x5153A0: "appendThread"}
# Known symbol -> main offset (only symbols seen in public mods; extend when resolved).
KNOWN_SYMBOLS = {"_ZN12StageFactory6createEjyjjjjj": 0x488940}

def _load_symbol_map():
    """Names -> main offsets (Orochi public syms, MIT; see compat_symbols.json). Missing file -> KNOWN_SYMBOLS only."""
    out = dict(KNOWN_SYMBOLS)
    try:
        doc = json.loads((Path(__file__).resolve().parent / "compat_symbols.json").read_text("utf-8"))
        if doc.get("build") == BUILD_ID:
            out.update({k: int(v, 16) for k, v in doc["symbols"].items()})
    except (OSError, ValueError, KeyError):
        pass
    return out

SYMBOL_MAP = _load_symbol_map()

def murmur3_32(data: bytes, seed=0):
    """MurmurHash3 x86_32 (Sail hashMurmur: symbol lookups without debug info use this u32 of the mangled name)."""
    c1, c2, M = 0xCC9E2D51, 0x1B873593, 0xFFFFFFFF
    h, n = seed, len(data) // 4
    rotl = lambda x, r: ((x << r) | (x >> (32 - r))) & M
    for i in range(n):
        k = struct.unpack_from("<I", data, i * 4)[0]
        k = rotl((k * c1) & M, 15) * c2 & M
        h = (rotl(h ^ k, 13) * 5 + 0xE6546B64) & M
    t, k = data[n * 4:], 0
    if len(t) == 3: k ^= t[2] << 16
    if len(t) >= 2: k ^= t[1] << 8
    if len(t) >= 1:
        k ^= t[0]; k = rotl((k * c1) & M, 15) * c2 & M; h ^= k
    h ^= len(data)
    h ^= h >> 16; h = (h * 0x85EBCA6B) & M; h ^= h >> 13; h = (h * 0xC2B2AE35) & M; h ^= h >> 16
    return h

def symbol_offset(name):
    """Offset for a mangled name: known map, or Ghidra-style FUN_71xxxxxxxx/STUB_71xxxxxxxx in the name."""
    if name in SYMBOL_MAP: return SYMBOL_MAP[name]
    m = re.search(r"(?:FUN|STUB)_71([0-9A-Fa-f]{8})", name)
    return int(m.group(1), 16) if m else None
# HoopDX historical builds are full patched `exefs/main` files (HoopDX v0.1-v0.7, private user builds).
# Hashes of the NSO files and the main ranges they change vs the original main (offsets only, no bytes).
HOOPDX_MAIN_RANGES = [(0x4296CC, 0x42B25C, "HT2 (Hoop Trundling 2) script region"), (0xA66C50, 0xA66E50, "code cave at end of .text")]
KNOWN_MAINS = {
    # retail exefs main as shipped (LZ4-compressed NSO); same code as 30d5f1ce (pinned in HoopDX v0.1 manifest and in
    # source/switch_startup_plan.hpp as "source main").
    "494c35e74dae893615980134f8be7673779f8d4b9eb9601e0f1b130d5ee1870e": ("original main 03FF4A3B (retail NSO, unmodified)", []),
    "30d5f1cedf829ac51e4eaaa44bb6c72669c180cb102f6e02bd4a24d47313533f": ("original main 03FF4A3B (copy used by HoopDX v0.1 BASE)", []),
    "121c1aa371c825edc535db3c19721aff68489ae8ea6c0235a0e5b76537c67cd1": ("HoopDX v0.1 preset / v0.4 restore", [HOOPDX_MAIN_RANGES[1]]),
    "954b27739060578b8d5db0a0c9c15401e160d8e7433a7ca29c8a423b9f955067": ("HoopDX v0.4 A (57 originals, guard)", HOOPDX_MAIN_RANGES),
    "8830356226446414949d123000a8560eb9bb87e670d8d4cef52a22b57f59db95": ("HoopDX v0.4 B (final, no abort)", HOOPDX_MAIN_RANGES),
    "08f7263167f4fe3e0e962b4b08a6b398baf75f53abcdb6e2e5f0271af4612c18": ("HoopDX v0.5", HOOPDX_MAIN_RANGES),
    "320082186e91269f24bb2ff66e8f5b1966e6babe43fd2c89376e2fcd2fc41f73": ("HoopDX v0.6", HOOPDX_MAIN_RANGES),
    "2db1421d7d64c5a3ea718fff9146136d68f9bf2d3de5dfbf7e09b8c8797f25d8": ("HoopDX v0.7 test (skip basic beat 218)", HOOPDX_MAIN_RANGES),
}
# exefs/main.npdm of 03FF4A3B (hashes published in angelcraft/Orochi tools/npdm_one_svc.py; no bytes here).
KNOWN_NPDMS = {
    "9ac7be05fbefa81857e23f43b905ba4efad38f948b02bfc842b844b9b6edd5cd": "main.npdm original 03FF4A3B",
    "d9e0905b221f4960ddfebf5bf9be1712513513fa0018edb97b6d2bd46d123abc": "main.npdm candidato Orochi (+svcMapProcessMemory 0x74)",
    "f9e0f4945021c5ed75adee90a96642fbf18a6e418a744a746ee9061c363ad127": "main.npdm del Orochi Recorder (+svcMapProcessMemory 0x74, ACID firmado modificado)",
}

# Orochi Recorder (angelcraft/Orochi experiment/groove-recorder-all-games) writes one header per session:
#   GROOVE_SESSION3 <session> <tickfreq> stage wait hoop sfx bgm subscene cues threads gameplay
#   GROOVE_DIAG native_hooks attached= evaluated= dispatched= advanced= rearmed=
#   GROOVE_DIAG selection_guard installed= ...
# Only these install COUNTS are reported (never session ids, events or file contents).
RECORDER_HEADER = re.compile(rb"GROOVE_SESSION3 \d+ \d+ (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)")
RECORDER_NATIVE = re.compile(rb"GROOVE_DIAG native_hooks attached=(\d+) evaluated=(\d+) dispatched=(\d+) advanced=(\d+) rearmed=(\d+)")
RECORDER_GUARD = re.compile(rb"GROOVE_DIAG selection_guard installed=(\d+) budget=(\d+)")
RECORDER_FIELDS = ("stage", "wait", "hoop", "sfx", "bgm", "subscene", "cues", "threads", "gameplay")
RECORDER_EXPECTED_A190D14 = {"stage": 1, "wait": 1, "hoop": 1, "sfx": 1, "bgm": 1, "subscene": 1, "cues": 1, "threads": 1, "gameplay": 84,
                             "attached": 1, "evaluated": 1, "dispatched": 1, "advanced": 1, "rearmed": 1}

def recorder_headers(root: Path):
    """Install counts from the Recorder's own session headers under sd:/Orochi (first 1 MiB of each file)."""
    out = []
    d = root / "Orochi"
    if _is_link(d) or not d.is_dir(): return out
    for p in sorted(d.iterdir()):
        if _is_link(p) or not p.is_file() or not p.name.startswith("groove-recorder"): continue
        with open(p, "rb") as f: data = f.read(1 << 20)
        h = RECORDER_HEADER.search(data); n = RECORDER_NATIVE.search(data); g = RECORDER_GUARD.search(data)
        if not (h or n or g): continue
        e = {"file_sha256_prefix": hashlib.sha256(p.read_bytes()).hexdigest()[:12]}
        if h: e.update({k: int(v) for k, v in zip(RECORDER_FIELDS, h.groups())})
        if n: e.update({k: int(v) for k, v in zip(("attached", "evaluated", "dispatched", "advanced", "rearmed"), n.groups())})
        if g: e["selection_guard_installed"] = int(g.group(1)); e["selection_guard_budget"] = int(g.group(2))
        e["matches_a190d14_full_install"] = all(e.get(k) == v for k, v in RECORDER_EXPECTED_A190D14.items())
        out.append(e)
    return out

RECLASS = {"ALTA": "BAJA", "MEDIA": "INFO"}
RECORDER_REVIEW = "revisión de fuente Orochi Recorder a190d14 (reports/GE-151/OROCHI_RECORDER_REVIEW.md): registra y llama al original con los mismos argumentos, sin bloquear; identidad binaria NO reproducida"

def recorder_confirmed(rep):
    h = rep.get("recorder_headers") or []
    return bool(h) and all(x.get("matches_a190d14_full_install") for x in h)

def reclassify_by_source(rep):
    """Hooked-engine-call findings of a Recorder module whose own headers prove the a190d14 full install: ALTA->BAJA, MEDIA->INFO (basis recorded)."""
    if not recorder_confirmed(rep): return
    rec = {f"exefs/{s}" for s, m in rep["modules"].items() if m.get("recorder")} | {s for s, m in rep["modules"].items() if m.get("recorder")}
    for c in rep["conflicts"]:
        if c.get("kind") == "hooked_engine_call" and c["source"] in rec and c["severity"] in RECLASS:
            c["reclassified_from"] = c["severity"]; c["severity"] = RECLASS[c["severity"]]; c["basis"] = RECORDER_REVIEW
    order = {"ALTA": 0, "MEDIA": 1, "BAJA": 2, "INFO": 3}
    rep["conflicts"].sort(key=lambda c: (order[c["severity"]], c["source"], c["engine_off"]))
    rep["summary"] = {k: sum(1 for c in rep["conflicts"] if c["severity"] == k) for k in order}

LEGACY_IPS_CELLS = [[hex(0xAE0B00 + 8 * r), 8] for r in range(5)]   # GrooveHT3 v0.3.9..v0.5 IPS: kGrid world1 col9 rows 0-4

def patch_crosscheck(item, recs, conflicts, info):
    """Shared by analyze() and reanalyze(): engine-site cross-check of one build-matching patch + legacy IPS identification."""
    site_conflicts(item["path"], [(o, o + s, "parche estático en código") for o, s in recs if o < MAIN_TEXT_END], "alta", conflicts)
    site_conflicts(item["path"], [(o, o + s, "parche estático en datos") for o, s in recs if o >= MAIN_TEXT_END], "alta", conflicts, how="data")
    if [[hex(o), s] for o, s in recs] == LEGACY_IPS_CELLS:
        info.append({"topic": "IPS legada GrooveHT3", "detail": f"{item['path']}: 5 registros de 8 B solo en datos (kGrid world1 col9 filas 0-4, 0xAE0B00-0xAE0B28); ningún registro en .text ni en firmas/hooks del motor"})

def npdm_info(sha: str):
    k = KNOWN_NPDMS.get(sha)
    return {"topic": "main.npdm", "detail": (k or "main.npdm desconocido (no es el original ni los de Orochi conocidos)") + f" ({sha[:8]}); "
            "el motor no lo modifica; quien lo instaló debe restaurarlo"}

# Groove-family research modules whose public source is in this repo (main branch `source/`).
GROOVE_RESEARCH_SITES = [
    ("Hoop3/MenuColumn text patch (BL rewrite -> title)", 0x1D0204, 4), ("Hoop3/MenuColumn text patch (BL rewrite -> instruction)", 0x1D0240, 4),
    ("MenuColumn candidate hook navigate", 0x1D2800, ENVELOPE), ("MenuColumn candidate hook gate", 0x1CC420, ENVELOPE),
    ("MenuColumn candidate hook refresh", 0x1CC190, ENVELOPE), ("MenuColumn candidate hook save cursor", 0x4890, ENVELOPE),
]
RISKY_IMPORTS = {
    "thread": ("CreateThread", "StartThread"), "tls": ("AllocateTlsSlot", "SetTlsValue", "GetTlsValue"),
    "heap": ("malloc", "_Znwm", "_Znam", "aligned_alloc", "SetMemoryHeapSize", "InitializeAllocator", "StandardAllocator"),
    "fs": ("MountSdCard", "MountSdCardForDebug", "OpenFile", "CreateFile", "CreateDirectory", "WriteFile", "DeleteFile", "RenameFile", "Commit"),
    "hid/input": ("hid",), "socket/net": ("socket", "nifm", "Socket"),
}
SVC_NAMES = {0x01: "SetHeapSize", 0x02: "SetMemoryPermission", 0x04: "MapMemory", 0x05: "UnmapMemory", 0x06: "QueryMemory", 0x08: "CreateThread",
             0x09: "StartThread", 0x0B: "SleepThread", 0x13: "MapSharedMemory", 0x15: "CreateTransferMemory", 0x16: "CloseHandle",
             0x1A: "ArbitrateLock", 0x1B: "ArbitrateUnlock", 0x21: "SendSyncRequest", 0x26: "Break", 0x27: "OutputDebugString",
             0x29: "GetInfo", 0x4B: "CreateCodeMemory", 0x4C: "ControlCodeMemory", 0x73: "SetProcessMemoryPermission",
             0x77: "MapProcessCodeMemory", 0x78: "UnmapProcessCodeMemory"}

# ----------------------------------------------------------------------------------------------- safe filesystem
class InputError(ValueError): pass

def _is_link(p: Path) -> bool:
    try: st = os.lstat(p)
    except OSError: return False
    if stat.S_ISLNK(st.st_mode): return True
    attrs = getattr(st, "st_file_attributes", 0)            # Windows reparse points / junctions
    return bool(attrs & 0x400)

def safe_walk(root: Path, rel: str):
    """Yield (relative posix path, Path) of regular files; refuse links/reparse points/devices/oversize."""
    base = root / rel
    if not base.exists(): return
    if _is_link(base): raise InputError("enlace/reparse point rechazado: " + rel)
    count = 0
    for d, dirs, files in os.walk(base, followlinks=False):
        dp = Path(d)
        for n in list(dirs):
            if _is_link(dp / n): raise InputError("enlace/reparse point rechazado: " + (dp / n).relative_to(root).as_posix())
        dirs.sort()
        for n in sorted(files):
            p = dp / n; relp = p.relative_to(root).as_posix()
            if _is_link(p): raise InputError("enlace/reparse point rechazado: " + relp)
            st = os.lstat(p)
            if not stat.S_ISREG(st.st_mode): raise InputError("entrada no regular rechazada: " + relp)
            if st.st_size > MAX_FILE: raise InputError("archivo demasiado grande: " + relp)
            count += 1
            if count > MAX_FILES: raise InputError("demasiados archivos bajo " + rel)
            yield relp, p

def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
    return h.hexdigest()

def validate_root(root: Path) -> Path:
    if not root.exists() or not root.is_dir(): raise InputError("la copia no existe o no es una carpeta")
    if _is_link(root): raise InputError("la raíz de la copia es un enlace")
    exefs = root / "atmosphere" / "contents" / TITLE / "exefs"
    for p in (root / "atmosphere", root / "atmosphere" / "contents", root / "atmosphere" / "contents" / TITLE, exefs):
        if _is_link(p): raise InputError("enlace rechazado en " + p.relative_to(root).as_posix())
    if not exefs.is_dir():
        raise InputError("copia incompleta: falta atmosphere/contents/%s/exefs (copia la carpeta completa, sin modificarla)" % TITLE)
    return root.resolve()

def check_output(out: Path, inputs):
    o = out.resolve()
    for i in inputs:
        if i is None: continue
        i = Path(i).resolve()
        if o == i or i in o.parents: raise InputError("la salida debe estar FUERA de la copia analizada")
    if o.exists() and any(o.iterdir()): raise InputError("la carpeta de salida ya existe y no está vacía")
    return o

# ----------------------------------------------------------------------------------------------- binary formats
def lz4_block_decompress(src: bytes, size: int) -> bytes:
    out = bytearray(); i = 0; n = len(src)
    while i < n:
        tok = src[i]; i += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                if i >= n: raise ValueError("LZ4 truncado")
                b = src[i]; i += 1; lit += b
                if b != 255: break
        if i + lit > n: raise ValueError("LZ4 literales truncados")
        out += src[i:i + lit]; i += lit
        if i >= n: break
        if i + 2 > n: raise ValueError("LZ4 offset truncado")
        off = src[i] | (src[i + 1] << 8); i += 2
        if off == 0 or off > len(out): raise ValueError("LZ4 offset inválido")
        ml = (tok & 15) + 4
        if (tok & 15) == 15:
            while True:
                if i >= n: raise ValueError("LZ4 truncado")
                b = src[i]; i += 1; ml += b
                if b != 255: break
        start = len(out) - off
        if off >= ml: out += out[start:start + ml]
        else:
            chunk = bytes(out[start:])
            out += (chunk * (ml // off + 1))[:ml]
        if len(out) > size: raise ValueError("LZ4 excede el tamaño declarado")
    if len(out) != size: raise ValueError("LZ4 tamaño final distinto")
    return bytes(out)

class Image:
    """Flat module image: segments [(name, vaddr, bytes)], build id, format."""
    def __init__(self, fmt, segs, build_id, notes=None):
        self.fmt, self.segs, self.build_id, self.notes = fmt, segs, build_id, notes or []
        end = max(v + len(b) for _, v, b in segs) if segs else 0
        self.mem = bytearray(end)
        for _, v, b in segs: self.mem[v:v + len(b)] = b
    def seg(self, name):
        for s in self.segs:
            if s[0] == name: return s
        return None
    def seg_hashes(self): return {n: hashlib.sha256(b).hexdigest() for n, _, b in self.segs}
    def u32(self, a): return struct.unpack_from("<I", self.mem, a)[0] if 0 <= a <= len(self.mem) - 4 else None
    def u64(self, a): return struct.unpack_from("<Q", self.mem, a)[0] if 0 <= a <= len(self.mem) - 8 else None

def load_nso(data: bytes) -> Image:
    if len(data) < 0x100 or data[:4] != b"NSO0": raise ValueError("no es NSO0")
    flags = struct.unpack_from("<I", data, 0xC)[0]; segs = []; notes = []
    for i, name in enumerate(("text", "rodata", "data")):
        fo, mo, sz = struct.unpack_from("<III", data, 0x10 + i * 0x10)
        csz = struct.unpack_from("<I", data, 0x60 + i * 4)[0]
        if sz > MAX_FILE or fo + (csz if flags & (1 << i) else sz) > len(data): raise ValueError("segmento NSO fuera de rango")
        raw = data[fo:fo + csz] if flags & (1 << i) else data[fo:fo + sz]
        b = lz4_block_decompress(raw, sz) if flags & (1 << i) else raw
        if flags & (8 << i):
            want = data[0xA0 + i * 0x20:0xC0 + i * 0x20]
            if hashlib.sha256(b).digest() != want: raise ValueError("hash de segmento NSO no coincide")
            notes.append(name + " hash OK")
        segs.append((name, mo, b))
    return Image("NSO0", segs, data[0x40:0x60].hex().upper(), notes)

def load_elf(data: bytes) -> Image:
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1: raise ValueError("no es ELF64 LE")
    phoff, = struct.unpack_from("<Q", data, 0x20); phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
    segs = []
    for k in range(phnum):
        t, fl, off, va, _, fsz, msz = struct.unpack_from("<IIQQQQQ", data, phoff + k * phentsize)
        if t == 1:
            if off + fsz > len(data) or msz > MAX_FILE: raise ValueError("segmento ELF fuera de rango")
            name = "text" if fl & 1 else ("data" if fl & 2 else "rodata")
            segs.append((name, va, data[off:off + fsz] + bytes(msz - fsz)))
    return Image("ELF", segs, "")

def load_module(p: Path) -> Image:
    data = p.read_bytes()
    if data[:4] == b"NSO0": return load_nso(data)
    if data[:4] == b"\x7fELF": return load_elf(data)
    raise ValueError("formato desconocido (ni NSO0 ni ELF)")

def load_reference_main(p: Path) -> bytes:
    data = p.read_bytes()
    if data[:4] in (b"NSO0", b"\x7fELF"): return bytes((load_nso if data[:4] == b"NSO0" else load_elf)(data).mem)
    return data  # flat decompressed image

def build_id_matches(hexid: str) -> bool:
    a = hexid.upper().rstrip("0"); b = BUILD_ID.upper().rstrip("0")
    return a == b

# ----------------------------------------------------------------------------------------------- module analysis
def module_name(img: Image):
    ro = img.seg("rodata")
    if not ro: return None
    b = ro[2]
    if len(b) >= 8:
        zero, ln = struct.unpack_from("<II", b, 0)
        if zero == 0 and 0 < ln < 0x200 and 8 + ln <= len(b):
            s = b[8:8 + ln].split(b"\0")[0]
            if s and all(32 <= c < 127 for c in s): return s.decode()
    return None

def strings(img: Image, minlen=4):
    out = []
    for name in ("rodata", "data"):
        s = img.seg(name)
        if not s: continue
        for m in re.finditer(rb"[\x20-\x7e]{%d,}" % minlen, s[2]):
            out.append(m.group().decode())
    return out

def dynamic_imports(img: Image):
    """Undefined dynamic symbols via MOD0 -> .dynamic (DT_SYMTAB/DT_STRTAB)."""
    t = img.seg("text")
    if not t: return [], []
    mod0 = img.u32(t[1] + 4)
    if mod0 is None or img.mem[mod0:mod0 + 4] != b"MOD0": return [], ["MOD0 no encontrado"]
    dyn = mod0 + struct.unpack_from("<i", img.mem, mod0 + 4)[0]
    tags = {}
    for k in range(512):
        tag, val = img.u64(dyn + k * 16), img.u64(dyn + k * 16 + 8)
        if tag is None or tag == 0: break
        tags.setdefault(tag, val)
    if 5 not in tags or 6 not in tags: return [], ["sin tabla dinámica"]
    strtab, symtab, strsz, syment = tags[5], tags[6], tags.get(10, 0), tags.get(11, 24)
    imports, exports = [], []
    a = symtab
    while a + syment <= len(img.mem) and a < strtab and len(imports) + len(exports) < 20000:
        nm, info, other, shndx, val, sz = struct.unpack_from("<IBBHQQ", img.mem, a)
        if nm and nm < strsz:
            end = img.mem.find(b"\0", strtab + nm)
            name = bytes(img.mem[strtab + nm:end]).decode("ascii", "replace")
            (imports if shndx == 0 else exports).append(name)
        a += syment
    return sorted(set(imports)), sorted(set(exports))

def _sext(v, bits): return v - (1 << bits) if v & (1 << (bits - 1)) else v

ABS, REL = "abs", "rel"   # register knowledge: absolute constant, or (unknown main base) + offset

def scan_code(img: Image):
    """Linear scan of .text tracking per-register knowledge:
       MOVZ/MOVK/MOVN/LDR-literal -> absolute constants; ADD #imm,LSL#12 on an unknown base -> main-relative offset,
       ADD #imm / ADD reg,reg(abs) / MOV keep it. BL/B(tail)/BLR record uses. Caller-saved x0-x18 die at calls."""
    t = img.seg("text")
    res = {"refs": [], "svc": set(), "consts": set()}
    if not t: return res
    base, code = t[1], t[2]
    regs = {}
    def emit(pc, kind, val, use, target=None, reg=None):
        res["refs"].append({"pc": pc, "kind": kind, "off": val, "use": use, "target": target, "reg": reg})
    for i in range(0, len(code) - 3, 4):
        w = struct.unpack_from("<I", code, i)[0]; pc = base + i
        op = w & 0x7F800000
        if op == 0x52800000:                                     # MOVZ
            rd, imm, hw = w & 31, (w >> 5) & 0xFFFF, (w >> 21) & 3
            regs[rd] = (ABS, imm << (16 * hw)); res["consts"].add(regs[rd][1] & 0xFFFFFFFF)
        elif op == 0x72800000:                                   # MOVK
            rd, imm, hw = w & 31, (w >> 5) & 0xFFFF, (w >> 21) & 3
            if rd in regs and regs[rd][0] == ABS:
                v = (regs[rd][1] & ~(0xFFFF << (16 * hw))) | (imm << (16 * hw)); regs[rd] = (ABS, v); res["consts"].add(v & 0xFFFFFFFF)
            else: regs.pop(rd, None)
        elif op == 0x12800000:                                   # MOVN
            regs.pop(w & 31, None)
        elif (w & 0xBF000000) == 0x18000000:                     # LDR literal
            rd = w & 31; lit = pc + _sext((w >> 5) & 0x7FFFF, 19) * 4
            v = img.u64(lit) if (w >> 30) & 1 else img.u32(lit)
            if v is None: regs.pop(rd, None)
            else: regs[rd] = (ABS, v); res["consts"].add(v & 0xFFFFFFFF)
        elif (w & 0x7F800000) == 0x11000000:                     # ADD (immediate), 32/64, sh in bit 22
            rd, rn, imm, sh = w & 31, (w >> 5) & 31, (w >> 10) & 0xFFF, (w >> 22) & 1
            add = imm << 12 if sh else imm
            k = regs.get(rn)
            if rn == 31: regs.pop(rd, None)                      # sp-relative
            elif k and k[0] == REL: regs[rd] = (REL, k[1] + add)
            elif k is None and sh and add: regs[rd] = (REL, add)
            elif k and k[0] == ABS and rn != rd: regs.pop(rd, None)
            else: regs.pop(rd, None)
        elif (w & 0x7F200000) == 0x0B000000:                     # ADD (shifted register)
            rd, rn, rm = w & 31, (w >> 5) & 31, (w >> 16) & 31
            kn, km = regs.get(rn), regs.get(rm)
            if km and km[0] == ABS and kn is None and ((w >> 22) & 3) == 0 and ((w >> 10) & 63) == 0: regs[rd] = (REL, km[1])
            elif kn and kn[0] == ABS and km is None and ((w >> 10) & 63) == 0: regs[rd] = (REL, kn[1])
            else: regs.pop(rd, None)
        elif (w & 0x7FE0FFE0) == 0x2A0003E0:                     # MOV (ORR Rd, ZR, Rm)
            rd, rm = w & 31, (w >> 16) & 31
            if rm in regs: regs[rd] = regs[rm]
            else: regs.pop(rd, None)
        elif (w & 0xFC000000) in (0x94000000, 0x14000000):       # BL / B (tail call when it leaves)
            target = pc + _sext(w & 0x3FFFFFF, 26) * 4
            for r in range(0, 4):
                k = regs.get(r)
                if k and k[0] == REL: emit(pc, REL, k[1], "arg", target, r)
                elif k and k[0] == ABS: emit(pc, ABS, k[1], "arg", target, r)
            if w & 0x80000000:
                for r in list(regs):
                    if r <= 18: regs.pop(r)
            else: regs.clear()
        elif (w & 0xFFFFFC1F) in (0xD63F0000, 0xD61F0000):       # BLR / BR
            rn = (w >> 5) & 31; k = regs.get(rn)
            if k and k[0] == REL: emit(pc, REL, k[1], "call" if w & 0x200000 else "jump")
            if w & 0x200000:
                for r in list(regs):
                    if r <= 18: regs.pop(r)
            else: regs.clear()
        elif w == 0xD65F03C0: regs.clear()                       # RET
        elif (w & 0xFFE0001F) == 0xD4000001: res["svc"].add((w >> 5) & 0xFFFF)
        elif (w & 0x3B000000) == 0x39000000 or (w & 0x3B200C00) == 0x38200800:   # LDR/STR (unsigned imm / reg)
            rt, rn = w & 31, (w >> 5) & 31; k = regs.get(rn)
            if k and k[0] == REL and in_main_image(k[1]): emit(pc, REL, k[1], "mem")
            if (w >> 22) & 1: regs.pop(rt, None)                 # load writes Rt
        else:
            # unknown instruction: if it writes a GPR in bits 0-4 it may clobber; drop conservatively for DP classes
            if (w >> 25) & 0b111 in (0b100, 0b101, 0b000):
                regs.pop(w & 31, None)
    return res

def in_main_code(v): return 0x1000 <= v < MAIN_TEXT_END and not v & 3
def in_main_image(v): return 0x1000 <= v < MAIN_IMAGE_END

def data_tables(img: Image):
    """u32/u64 values in rodata/data that look like main code offsets and appear in runs (>=3 within 0x60 bytes)."""
    found = []
    for name in ("rodata", "data"):
        sg = img.seg(name)
        if not sg: continue
        b = sg[2]; hits = []
        for j in range(0, len(b) - 3, 4):
            v = struct.unpack_from("<I", b, j)[0]
            if in_main_code(v) and v >= 0x2000:
                hits.append((sg[1] + j, v))
        for idx, (a, v) in enumerate(hits):
            near = sum(1 for a2, _ in hits[max(0, idx - 3):idx + 4] if abs(a2 - a) <= 0x60)
            if near >= 3: found.append(v)
    return sorted(set(found))

def hook_candidates(img: Image):
    """High: main offset passed as argument to a function that receives such offsets >= 2 times (installer:
    Hakkun installAtMainOffset / writeBranch*AtMainOffset). Medium: passed once, or in data tables.
    Calls (BLR) into main are reported separately (calling is not hooking). Low: other main-relative values."""
    sc = scan_code(img)
    per_target = {}
    for r in sc["refs"]:
        if r["use"] == "arg" and in_main_code(r["off"]) and (r["kind"] == REL or r["off"] >= 0x2000):
            per_target.setdefault(r["target"], set()).add(r["off"])
    installers = {t: v for t, v in per_target.items() if len(v) >= 2}
    high = sorted({o for v in installers.values() for o in v})
    medium = sorted({o for v in per_target.values() for o in v} - set(high))
    calls = sorted({r["off"] for r in sc["refs"] if r["use"] in ("call", "jump") and in_main_code(r["off"])})
    mem = sorted({r["off"] for r in sc["refs"] if r["use"] == "mem"})
    tables = [v for v in data_tables(img) if v not in high]
    low = sorted({r["off"] for r in sc["refs"] if r["kind"] == REL and in_main_code(r["off"])} - set(high) - set(medium) - set(calls))
    return {"high": high, "medium": medium, "tables": tables, "low": low, "calls": calls, "mem": mem,
            "installer_functions": len(installers), "svc": sorted(sc["svc"]), "consts": sc["consts"]}

def sail_symbols(img: Image, consts):
    """Sail symbol DB: murmur hashes of known names. In code constants -> the module looks the symbol up
    (installAtSym hook or call through lookupSymbol). Only in data -> DB entry (available, not necessarily used)."""
    words = set()
    for name in ("rodata", "data"):
        sg = img.seg(name)
        if sg: words.update(struct.unpack_from("<I", sg[2], j)[0] for j in range(0, len(sg[2]) - 3, 4))
    used, db = {}, {}
    for n, o in SYMBOL_MAP.items():
        h = murmur3_32(n.encode())
        if h in consts: used[n] = o
        elif h in words: db[n] = o
    return used, db

def classify_imports(imports):
    out = {}
    for k, keys in RISKY_IMPORTS.items():
        hit = sorted({i for i in imports for key in keys if key in i})
        if hit: out[k] = hit[:40]
    return out

def path_strings(strs):
    paths = sorted({s[:160] for s in strs if re.search(r"[A-Za-z0-9_]+:/", s) or s.startswith(("sd:/", "/groove", "groove/"))})
    mounts = sorted({m.group(1) for s in paths for m in [re.match(r"^([A-Za-z0-9_\-]{1,31}):/", s)] if m})
    return paths[:200], mounts

# Engine-called functions whose foreign hooking is ALTA: they run in every Seq thread / scene switch or inside the
# B2 teardown path (a hook that blocks, keeps scene pointers or skips orig breaks the barrier or the session).
HIGH_RISK_CALLS = {0x514D70, 0x514DD0, 0x514A90, 0x5153A0, 0x514FB0, 0x514FD0, 0x514FF0, 0x4D9DC0, 0x4D9EC0, 0x4DAA70, 0x4D9EA0,
                   0x509570, 0x4DFB60, 0x4DFC70, 0x4E02F0, 0x130500, 0x138D40}

def hooked_call_conflict(label, o, high_conf):
    sev = "ALTA" if o in HIGH_RISK_CALLS else "MEDIA"
    return {"severity": sev, "source": label, "what": f"engancha {ENGINE_CALLS[o]}, función que el motor LLAMA: nuestras llamadas pasan por su hook"
            + (" (hilos Seq / cambio de escena / teardown B2: revisar su cuerpo)" if sev == "ALTA" else ""),
            "range": [hex(o), hex(o + ENVELOPE)], "engine_site": ENGINE_CALLS[o], "engine_off": hex(o),
            "category": "llamadas del motor", "kind": "hooked_engine_call", "confidence": "alta" if high_conf else "media"}

def orochi_semantics(slot, hooked, called):
    """Facts derived from THIS binary's sites only (v1 printed dd58f3f semantics for any Orochi-like module)."""
    out = []
    if 0x416220 in hooked:
        out.append({"topic": "Orochi (semántica)", "detail": f"{slot}: sustituye la entrada del Remix 20 (0x416220); el motor usa R21/HT2, distintos"})
    if 0x488940 in hooked:
        out.append({"topic": "Orochi (semántica)", "detail": f"{slot}: engancha StageFactory::create (0x488940), por encima de nuestros ctor hooks R21/HT2: debe llamar a orig"})
    if 0x137050 in called:
        out.append({"topic": "Orochi (semántica)", "detail": f"{slot}: llama a InitGameplay (0x137050), que el motor engancha: passthrough fuera de sesión (cubierto en emulación)"})
    rec = sorted(o for o in hooked if o in ENGINE_CALLS and ENGINE_CALLS[o].startswith("cue:"))
    if len(rec) >= 5:
        out.append({"topic": "Orochi (semántica)", "detail": f"{slot}: engancha {len(rec)} funciones de cue que los charts del motor también llaman (perfil de grabador)"})
    return out

def identify_orochi(offs, strs, syms, sail_used=()):
    if not any(any(k in st for k in OROCHI_STRINGS) for st in strs): return None
    offs = set(offs); used = set(sail_used); per = []
    for commit, date, sites, symlist in OROCHI_VERSIONS:
        missing, extra = sites - offs, offs - sites
        per.append({"commit": commit, "date": date, "matched": len(sites) - len(missing), "of": len(sites),
                    "missing": sorted(hex(x) for x in missing), "extra": sorted(hex(x) for x in extra)[:50],
                    "symbol_hooks_missing": sorted(set(symlist) - used), "symbol_hooks_extra": sorted(used - set(symlist))})
    best = min(per, key=lambda v: (len(v["missing"]) + len(v["extra"]) + len(v["symbol_hooks_missing"]) + len(v["symbol_hooks_extra"]), -v["matched"]))
    bm = {int(x, 16) for x in best["missing"]}; be = {int(x, 16) for x in best["extra"]}
    moved = sorted([hex(a), hex(b)] for a in bm for b in be if abs(a - b) <= 0x100)
    out = {"closest_public_commit": best["commit"], "date": best["date"], "matched": best["matched"], "of": best["of"],
           "missing": best["missing"], "extra_in_binary": best["extra"], "possibly_moved": moved,
           "symbol_hooks": sorted(used), "symbol_hooks_missing": best["symbol_hooks_missing"], "symbol_hooks_extra": best["symbol_hooks_extra"],
           "per_version": per}
    union = len(set(offs) | next(v for c, d, v, _ in OROCHI_VERSIONS if c == best["commit"]))
    out["similarity"] = round(best["matched"] / union, 3) if union else 0.0
    out["exact"] = not (best["missing"] or best["extra"] or best["symbol_hooks_missing"] or best["symbol_hooks_extra"])
    out["classification"] = ("versión pública" if out["exact"] else
                             "variante cercana de una versión pública" if out["similarity"] >= 0.5 else
                             "derivado/fork: comparte el esqueleto Orochi (Hakkun+Sail) pero no el conjunto de hooks de ninguna versión")
    out["fork_or_unpublished"] = not out["exact"]
    out["note"] = "Orochi no publica binarios: identificación por conjunto de sitios (offset + símbolo Sail), no por hash. Un fork o un build local puede diferir."
    return out

# ----------------------------------------------------------------------------------------------- patches
def parse_ips(data: bytes):
    if data.startswith(b"IPS32"): pos, w, eof = 5, 4, b"EEOF"
    elif data.startswith(b"PATCH"): pos, w, eof = 5, 3, b"EOF"
    else: raise ValueError("no es IPS/IPS32")
    out = []
    while True:
        if pos == len(data): raise ValueError("falta el marcador EOF")
        if data[pos:pos + len(eof)] == eof:
            rest = len(data) - (pos + len(eof))
            if rest in (0, 3) if w == 3 else rest in (0, 4): break     # optional truncate size
            if rest < 0: raise ValueError("EOF truncado")
            # 'EOF' bytes can be a legitimate offset; fall through only if a full record fits
        if pos + w + 2 > len(data): raise ValueError("registro truncado")
        off = int.from_bytes(data[pos:pos + w], "big"); pos += w
        size = int.from_bytes(data[pos:pos + 2], "big"); pos += 2
        if size == 0:
            if pos + 3 > len(data): raise ValueError("registro RLE truncado")
            size = int.from_bytes(data[pos:pos + 2], "big"); pos += 3
            if size == 0: raise ValueError("RLE de longitud cero")
        else:
            if pos + size > len(data): raise ValueError("datos de registro truncados")
            pos += size
        out.append((off, size))
        if len(out) > 100000: raise ValueError("demasiados registros")
    return out

def parse_pchtxt(text: str):
    """IPSwitch .pchtxt: returns (build id or None, [(main offset, size)]), only enabled blocks."""
    bid, shift, enabled, recs = None, 0, False, []
    for raw in text.splitlines():
        line = raw.split("//")[0].strip()
        if not line: continue
        if line.startswith("@nsobid-"): bid = line[8:].strip().upper(); continue
        if line.startswith("@flag offset_shift"): shift = int(line.split()[-1], 0); continue
        if line.startswith("@enabled"): enabled = True; continue
        if line.startswith("@disabled") or line.startswith("@stop"): enabled = False; continue
        if line.startswith("@"): continue
        m = re.match(r"^([0-9A-Fa-f]{1,8})\s+(\"[^\"]*\"|[0-9A-Fa-f]+)$", line)
        if not m: raise ValueError("línea pchtxt no reconocida")
        if enabled:
            v = m.group(2)
            size = len(v) - 2 if v.startswith('"') else len(v) // 2
            recs.append((int(m.group(1), 16) + shift - 0x100, size))
    return bid, recs

# ----------------------------------------------------------------------------------------------- conflicts
def overlaps(lo, hi, s):
    return lo < s["off"] + s["size"] and s["off"] < hi

def severity_for(site, how):
    if how == "data":
        return "ALTA" if site["cat"] in CRITICAL_CATS and site["name"].startswith("kGrid world0") else "MEDIA"
    if site["kind"] in ("hook", "patch", "behav") and site["cat"] in CRITICAL_CATS: return "ALTA"
    if site["kind"] == "call" and site["cat"] in CRITICAL_CATS: return "ALTA"
    return "MEDIA"

def merge_ranges(ranges):
    out = []
    for lo, hi, label in sorted(ranges):
        if out and lo <= out[-1][1] and out[-1][2] == label: out[-1][1] = max(out[-1][1], hi)
        else: out.append([lo, hi, label])
    return [tuple(r) for r in out]

def site_conflicts(source, ranges, confidence, conflicts, how="code"):
    for lo, hi, label in merge_ranges(ranges):
        matched = [s for s in ENGINE_SITES if overlaps(lo, hi, s)]
        if len(matched) > 1: matched = [s for s in matched if not s["name"].startswith("kGrid (rest")]
        for s in matched:
            if True:
                sev = severity_for(s, "data" if s["kind"] == "data" else how)
                if confidence == "baja": sev = {"ALTA": "MEDIA", "MEDIA": "BAJA"}.get(sev, sev)
                conflicts.append({"severity": sev, "source": source, "what": label, "range": [hex(lo), hex(hi)],
                                  "engine_site": s["name"], "engine_off": hex(s["off"]), "category": s["cat"], "kind": s["kind"],
                                  "confidence": confidence})
        # same function vicinity (prologue area after our hook site)
        for s in ENGINE_SITES:
            if s["kind"] == "hook" and not overlaps(lo, hi, s) and s["off"] + s["size"] <= lo < s["off"] + 0x40:
                conflicts.append({"severity": "BAJA", "source": source, "what": label + " (misma función, cerca del sitio)",
                                  "range": [hex(lo), hex(hi)], "engine_site": s["name"], "engine_off": hex(s["off"]), "category": s["cat"],
                                  "kind": "vicinity", "confidence": confidence})

def check_main_words(mem: bytes, conflicts, source):
    bad = []
    for s in ENGINE_SITES:
        if not s["words"]: continue
        if s["off"] + 8 > len(mem): continue
        w = struct.unpack_from("<II", mem, s["off"])
        if w != s["words"]:
            bad.append(s["name"])
            conflicts.append({"severity": severity_for(s, "code"), "source": source, "what": "instrucciones distintas del main original en un sitio del motor",
                              "range": [hex(s["off"]), hex(s["off"] + 8)], "engine_site": s["name"], "engine_off": hex(s["off"]),
                              "category": s["cat"], "kind": s["kind"], "confidence": "alta"})
    return bad

def diff_ranges(a: bytes, b: bytes, limit=4096):
    out = []
    n = min(len(a), len(b))
    for j in range(0, n - 3, 4):
        if a[j:j + 4] != b[j:j + 4]:
            if out and out[-1][1] == j: out[-1][1] = j + 4
            else:
                out.append([j, j + 4])
                if len(out) > limit: break
    return out

# ----------------------------------------------------------------------------------------------- main analysis
SLOT_ORDER = ["rtld", "main", "subsdk0", "subsdk1", "subsdk2", "subsdk3", "subsdk4", "subsdk5", "subsdk6", "subsdk7", "subsdk8", "subsdk9", "sdk"]

def analyze(root: Path, reference_main: Path | None = None, detail: bool = False):
    root = validate_root(root)
    rep = {"tool": TOOL, "input": "copia local (ruta omitida)", "title": TITLE, "expected_build_id": BUILD_ID,
           "verified_on_hardware": False, "load_order_verified": False, "warnings": [], "files": {}, "modules": {},
           "patches": [], "conflicts": [], "info": [], "detail": detail}
    for rel in (f"atmosphere/contents/{TITLE}", "atmosphere/exefs_patches", "groove", "groove-diag", "Orochi", "switch", "config"):
        files = [{"path": r, "bytes": os.lstat(p).st_size, "sha256": sha256(p)} for r, p in safe_walk(root, rel)]
        if files or rel in (f"atmosphere/contents/{TITLE}",): rep["files"][rel] = files
        elif rel in ("atmosphere/exefs_patches", "groove"): rep["warnings"].append(f"no hay {rel} en la copia (¿no se copió?)")
    exefs = root / "atmosphere" / "contents" / TITLE / "exefs"
    slots = sorted([p.name for p in exefs.iterdir()], key=lambda n: SLOT_ORDER.index(n) if n in SLOT_ORDER else 99)
    rep["exefs_slots"] = slots
    present = [s for s in slots if s.startswith("subsdk")]
    rep["presumed_init_order"] = present
    rep["info"].append({"topic": "orden de carga", "detail": "presunto por índice de slot (no acreditado): " + " -> ".join(present) +
                        ". Los módulos ANTES de subsdk4 son visibles para las comprobaciones del motor (fail-closed); los de DESPUÉS envuelven nuestros hooks sin que el motor lo vea."})
    ref = load_reference_main(reference_main) if reference_main else None
    all_mounts = {}
    for d in sorted((root / "atmosphere" / "contents" / TITLE).iterdir()):
        if d.is_dir() and d.name not in ("exefs", "romfs", "cheats"):
            rep["info"].append({"topic": "carpetas ignoradas", "detail": f"contents/{TITLE}/{d.name}: Atmosphère no la carga (sólo exefs/romfs/cheats)"})
    for slot in slots:
        p = exefs / slot
        if _is_link(p) or not p.is_file(): continue
        if slot in ("main.npdm",) or slot.endswith(".npdm"):
            if slot == "main.npdm": rep["info"].append(npdm_info(sha256(p)))
            continue
        if slot not in SLOT_ORDER:
            rep["info"].append({"topic": "exefs", "detail": f"{slot}: nombre que el cargador no usa (se ignora); no es un módulo"}); continue
        m = {"slot": slot, "sha256": sha256(p), "bytes": p.stat().st_size}
        if slot.startswith("subsdk") and slot[6:].isdigit():
            m["init_position_vs_subsdk4"] = "antes (visible para el motor)" if int(slot[6:]) < 4 else ("slot del motor" if slot == "subsdk4" else "después (envuelve nuestros hooks)")
        rep["modules"][slot] = m
        try: img = load_module(p)
        except ValueError as e:
            m["error"] = str(e); rep["warnings"].append(f"{slot}: {e}"); continue
        m.update(format=img.fmt, build_id=img.build_id, segment_checks=img.notes, module_name=module_name(img))
        strs = strings(img)
        if slot == "main":
            m["build_id_matches"] = build_id_matches(img.build_id)
            if not m["build_id_matches"]:
                rep["conflicts"].append({"severity": "ALTA", "source": "exefs/main", "what": "Build ID de main distinto: el motor no hace nada",
                                         "range": None, "engine_site": "-", "engine_off": "-", "category": "identidad", "kind": "identity", "confidence": "alta"})
            known = KNOWN_MAINS.get(m["sha256"])
            m["known"] = known[0] if known else "desconocido (main modificado o comprimido de otra forma)"
            bad = check_main_words(bytes(img.mem), rep["conflicts"], "exefs/main modificado")
            m["engine_sites_changed"] = bad
            if known:
                site_conflicts("exefs/main (" + known[0] + ")", known[1], "alta", rep["conflicts"])
                for lo, hi, label in known[1]:
                    rep["conflicts"].append({"severity": "MEDIA" if lo < MAIN_TEXT_END - 0x1000 else "INFO", "source": "exefs/main (" + known[0] + ")",
                                             "what": label + ": cambia el comportamiento nativo que la fase 0 debe registrar", "range": [hex(lo), hex(hi)],
                                             "engine_site": "-", "engine_off": "-", "category": "HT2/HT3" if lo < MAIN_TEXT_END - 0x1000 else "otros",
                                             "kind": "semantic", "confidence": "alta"})
            if ref is not None:
                d = diff_ranges(ref, bytes(img.mem))
                m["diff_vs_reference"] = {"ranges": len(d), "first": [[hex(a), b - a] for a, b in d[:200]]}
                site_conflicts("exefs/main (diff con referencia)", [(a, b, "rango modificado") for a, b in d], "alta", rep["conflicts"])
            continue
        imports, exports = dynamic_imports(img)
        hc = hook_candidates(img)
        paths, mounts = path_strings(strs)
        dyn = set(imports) | set(exports)
        syms = sorted({s for s in strs if re.fullmatch(r"_Z[A-Za-z0-9_]{4,200}", s) and s not in dyn})
        m.update(imports_by_area=classify_imports(imports), import_count=len(imports), export_count=len(exports),
                 hook_sites_high=[hex(o) for o in hc["high"]], hook_sites_medium=[hex(o) for o in hc["medium"]][:300], data_table_offsets=len(hc["tables"]),
                 hook_sites_low_count=len(hc["low"]), main_calls=[hex(o) for o in hc["calls"]][:300], main_data_refs=len(hc["mem"]),
                 installer_functions=hc["installer_functions"], svc=[f"{i:#x} {SVC_NAMES.get(i, '?')}" for i in hc["svc"]],
                 sd_paths=paths, mount_names=mounts, symbol_hook_strings=syms[:100])
        sail_used, sail_db = sail_symbols(img, hc["consts"])
        import_calls = {n: symbol_offset(n) for n in imports if symbol_offset(n) is not None}
        rev = {}
        for n, o in SYMBOL_MAP.items(): rev.setdefault(o, n)
        site_name = {x["off"]: x["name"] for x in ENGINE_SITES}
        def name_of(o): return site_name.get(o) or ENGINE_CALLS.get(o) or rev.get(o) or ("init de Orochi (común a las 8 versiones)" if o == 0x50CBA0 else "")
        m["hook_sites_named"] = {hex(o): name_of(o) for o in sorted(set(hc["high"]) | set(hc["medium"]) | set(sail_used.values()))}
        hooked_calls = sorted(o for o in set(hc["high"]) | set(hc["medium"]) | set(sail_used.values()) if o in ENGINE_CALLS and o not in site_name)
        called_calls = sorted(o for o in set(hc["calls"]) | set(import_calls.values()) if o in ENGINE_CALLS)
        m["engine_called_functions_hooked"] = {hex(o): ENGINE_CALLS[o] for o in hooked_calls}
        m["engine_called_functions_also_called"] = {hex(o): ENGINE_CALLS[o] for o in called_calls}
        if detail:
            m["detail"] = {"segment_sha256": img.seg_hashes(),
                           "imports": sorted(imports)[:500], "exports_count": len(exports), "main_offsets_low": [hex(o) for o in hc["low"]][:500],
                           "main_data_refs": [hex(o) for o in hc["mem"]][:500], "main_calls_all": [hex(o) for o in hc["calls"]][:500],
                           "data_table_offsets": [hex(o) for o in hc["tables"]][:500], "sail_db_entries": len(sail_db)}
        m.update(sail_symbol_lookups={n: hex(o) for n, o in sorted(sail_used.items())}, sail_db_entries=len(sail_db) + len(sail_used),
                 main_functions_called_by_symbol={n: hex(o) for n, o in sorted(import_calls.items())})
        orochi = identify_orochi(hc["high"], strs, syms, sail_used.keys())
        if orochi:
            m["orochi"] = orochi
            rep["info"].extend(orochi_semantics(slot, set(hc["high"]) | set(sail_used.values()), set(import_calls.values()) | set(hc["calls"])))
        if "HoopDX" in (m["module_name"] or "") or any("HoopDX" in s for s in strs): m["hoopdx_module"] = True
        if any("groove-recorder" in s for s in strs) or "grooverec" in mounts: m["recorder"] = True
        if any(s.startswith("Groove Engine HT3") or "GrooveHT3" in s for s in strs): m["groove_engine"] = True
        if slot == "subsdk4" and not m.get("groove_engine"):
            rep["conflicts"].append({"severity": "ALTA", "source": slot, "what": "subsdk4 ocupado por un módulo que no parece Groove: no sustituir",
                                     "range": None, "engine_site": "-", "engine_off": "-", "category": "slot", "kind": "slot", "confidence": "media"})
        label = slot + (" (" + m["module_name"] + ")" if m["module_name"] else "")
        if m.get("groove_engine"):
            rep["info"].append({"topic": "motor Groove existente", "detail": f"{label}: motor Groove (se sustituye temporalmente y se restaura byte a byte); sus sitios coinciden con los nuestros por diseño"})
            continue
        site_conflicts(label, [(o, o + ENVELOPE, "hook/parche instalado por el módulo") for o in hc["high"]], "alta", rep["conflicts"])
        site_conflicts(label, [(o, o + ENVELOPE, "posible hook (offset pasado una vez como argumento)") for o in hc["medium"]], "media", rep["conflicts"])
        exact = {x["off"] for x in ENGINE_SITES}
        db_offs = set(sail_db.values()) | set(sail_used.values()) if len(sail_db) + len(sail_used) >= 5 else set()
        site_conflicts(label, [(o, o + 4, "offset exacto en una tabla de datos del módulo") for o in hc["tables"] if o in exact and o not in db_offs], "media", rep["conflicts"])
        if db_offs:
            rep["info"].append({"topic": "base de símbolos Sail", "detail": f"{label}: {len(db_offs)} símbolos en la base Sail (disponibles, no necesariamente usados); se ignoran como tablas"})
        site_conflicts(label, [(o, o + ENVELOPE, "hook o búsqueda por símbolo Sail " + n) for n, o in sail_used.items()], "media", rep["conflicts"])
        for o in hooked_calls: rep["conflicts"].append(hooked_call_conflict(label, o, o in hc["high"]))
        for n, o in sorted(import_calls.items()):
            for es in ENGINE_SITES:
                if es["kind"] == "hook" and es["off"] == o:
                    sev = "MEDIA" if es["cat"] in CRITICAL_CATS else "BAJA"
                    rep["conflicts"].append({"severity": sev, "source": label, "what": f"llama a {n} (función que el motor engancha): nuestro hook se ejecuta dentro de su flujo",
                                             "range": [hex(o), hex(o + 4)], "engine_site": es["name"], "engine_off": hex(o), "category": es["cat"],
                                             "kind": "call_into_hook", "confidence": "alta"})
        site_conflicts(label, [(o, o + 4, "offset de main en código (uso desconocido)") for o in hc["low"]], "baja", rep["conflicts"])
        for s in syms:
            if s in SYMBOL_MAP and s not in sail_used:
                o = SYMBOL_MAP[s]
                site_conflicts(label, [(o, o + ENVELOPE, "hook por símbolo " + s)], "media", rep["conflicts"])
        if syms:
            rep["info"].append({"topic": "hooks por símbolo", "detail": f"{label}: {len(syms)} nombres de símbolo; los no resueltos requieren revisión manual"})
        for mt in mounts: all_mounts.setdefault(mt, []).append(label)
        if OUR_MOUNT in mounts:
            rep["conflicts"].append({"severity": "ALTA", "source": label, "what": f"usa el mismo nombre de montaje '{OUR_MOUNT}:' que el motor",
                                     "range": None, "engine_site": "-", "engine_off": "-", "category": "SD", "kind": "mount", "confidence": "alta"})
        for pth in paths:
            tail = re.sub(r"^[A-Za-z0-9_\-]{1,31}:/", "", pth).lstrip("/")
            if tail.startswith(OUR_SD_ROOTS):
                rep["conflicts"].append({"severity": "ALTA", "source": label, "what": "usa rutas bajo sd:/groove/ (raíz del motor): " + pth[:80],
                                         "range": None, "engine_site": "-", "engine_off": "-", "category": "SD", "kind": "path", "confidence": "media"})
        for area in ("thread", "tls", "heap", "fs"):
            if area in m["imports_by_area"]:
                rep["info"].append({"topic": area, "detail": f"{label}: " + ", ".join(m["imports_by_area"][area][:6])})
        if any(x.startswith(("0x8 ", "0x1 ", "0x4b", "0x73", "0x77")) for x in m["svc"]):
            rep["info"].append({"topic": "svc", "detail": f"{label}: usa " + ", ".join(m["svc"])})
    for mt, who in all_mounts.items():
        if len(who) > 1:
            rep["conflicts"].append({"severity": "MEDIA", "source": ", ".join(who), "what": f"varios módulos montan '{mt}:' (el segundo montaje puede fallar)",
                                     "range": None, "engine_site": "-", "engine_off": "-", "category": "SD", "kind": "mount", "confidence": "media"})
    # groove research modules (public source) if a module claims those names
    for slot, m in rep["modules"].items():
        if m.get("module_name") in ("MenuColumn",) or (m.get("module_name") == "HoopDX" and slot in ("subsdk5", "subsdk6")):
            site_conflicts(f"{slot} ({m.get('module_name')}, sitios del código fuente público)", [(o, o + n, lbl) for lbl, o, n in GROOVE_RESEARCH_SITES], "media", rep["conflicts"])
    # patches
    for e in rep["files"].get("atmosphere/exefs_patches", []):
        p = root / e["path"]; name = os.path.basename(e["path"]); stem, ext = os.path.splitext(name)
        item = {"path": e["path"], "sha256": e["sha256"]}
        try:
            if ext.lower() == ".ips":
                item["build_id_matches"] = bool(re.fullmatch(r"[0-9A-Fa-f]{16,64}", stem)) and build_id_matches(stem)
                recs = [(o - 0x100, s) for o, s in parse_ips(p.read_bytes())]
            elif ext.lower() == ".pchtxt":
                bid, recs = parse_pchtxt(p.read_text("utf-8", "strict"))
                item["build_id_matches"] = bool(bid) and build_id_matches(bid)
            else:
                continue
        except (ValueError, UnicodeDecodeError) as x:
            item["error"] = str(x); rep["patches"].append(item)
            rep["conflicts"].append({"severity": "MEDIA", "source": e["path"], "what": "parche ilegible/truncado: " + str(x), "range": None,
                                     "engine_site": "-", "engine_off": "-", "category": "parches", "kind": "patch", "confidence": "alta"})
            continue
        item["records"] = len(recs); item["ranges"] = [[hex(o), s] for o, s in recs[:500]]
        rep["patches"].append(item)
        if item["build_id_matches"]:
            patch_crosscheck(item, recs, rep["conflicts"], rep["info"])
        else:
            rep["info"].append({"topic": "parches", "detail": e["path"] + ": no apunta al build 03FF4A3B exacto (no se aplica a este juego)"})
    # dedupe
    seen, uniq = set(), []
    for c in rep["conflicts"]:
        k = (c["severity"], c["source"], c["what"], c["engine_site"], tuple(c["range"] or ()))
        if k not in seen: seen.add(k); uniq.append(c)
    order = {"ALTA": 0, "MEDIA": 1, "BAJA": 2, "INFO": 3}
    rep["conflicts"] = sorted(uniq, key=lambda c: (order[c["severity"]], c["source"], c["engine_off"]))
    rep["summary"] = {k: sum(1 for c in rep["conflicts"] if c["severity"] == k) for k in order}
    rep["engine_sites_checked"] = len(ENGINE_SITES)
    rep["recorder_headers"] = recorder_headers(root)
    if rep["recorder_headers"]:
        last = rep["recorder_headers"][-1]
        rep["info"].append({"topic": "Orochi Recorder (cabeceras)", "detail": f"{len(rep['recorder_headers'])} sesiones con cabecera; última: "
                            + ", ".join(f"{k}={last[k]}" for k in RECORDER_EXPECTED_A190D14 if k in last)
                            + (" (instalación completa de a190d14)" if last["matches_a190d14_full_install"] else " (NO coincide con la instalación completa de a190d14)")})
    reclassify_by_source(rep)
    rep["missing_inventory"] = missing_inventory(rep)
    return rep

def missing_inventory(rep):
    """What this static report cannot establish; each item says how to close it."""
    miss = []
    mods = rep["modules"]
    if "main" not in mods: miss.append({"item": "exefs/main ausente en la copia", "how": "copiar atmosphere/contents/0100D9F01D474000/exefs completo (si no hay main, el juego usa el original: indicarlo)"})
    elif mods["main"].get("known", "").startswith("desconocido"):
        miss.append({"item": "main modificado con hash desconocido", "how": "repetir con --reference-main <main original> para obtener los rangos cambiados"})
    for slot, m in mods.items():
        if m.get("error"): miss.append({"item": f"{slot}: no se pudo analizar ({m['error'][:80]})", "how": "comprobar que la copia es íntegra; si es otro formato, indicarlo"})
        elif slot != "main" and not m.get("groove_engine") and not m.get("hook_sites_high") and not m.get("sail_symbol_lookups"):
            miss.append({"item": f"{slot} ({m.get('module_name')}): sin instalador de hooks reconocido", "how": "repetir con --detail; si sigue vacío, sus hooks requieren revisión manual"})
        o = m.get("orochi")
        if o and not o["exact"] and m.get("recorder") and recorder_confirmed(rep):
            miss.append({"item": f"{slot}: Orochi Recorder; sus cabeceras coinciden con la instalación completa de a190d14 (configuración), pero el binario no se ha reproducido",
                         "how": "build fijado (CI/docker) de a190d14 y comparar el hash del NSO; o el commit en la cabecera de sesión"})
        elif o and not o["exact"]:
            miss.append({"item": f"{slot}: Orochi no coincide con ninguna versión pública (más cercana {o['closest_public_commit']})",
                         "how": "indicar origen (fork/release/commit) y adjuntar la primera línea de sdmc:/Orochi/log.txt; repetir con --detail"})
    if "atmosphere/exefs_patches" not in rep["files"]: miss.append({"item": "atmosphere/exefs_patches no copiado", "how": "copiar la carpeta completa (aunque esté vacía, indicarlo)"})
    if not rep["files"].get("Orochi") and any(m.get("orochi") for m in mods.values()):
        miss.append({"item": "carpeta Orochi/ de la SD no copiada", "how": "copiar sd:/Orochi/ (log) para fechar la versión"})
    if "groove" not in rep["files"]: miss.append({"item": "sd:/groove no copiado", "how": "copiar sd:/groove completo (levels, slots.json, saves)"})
    miss.append({"item": "orden real de inicialización de módulos", "how": "no se obtiene de forma estática; se acredita en la fase 2 (líneas 'already hooked' del motor) o con el log de Orochi"})
    miss.append({"item": "versión de Atmosphère/firmware y estado de LayeredFS", "how": "indicarlo en texto (I7)"})
    return miss

def reanalyze(old: dict):
    """Re-run the current cross-check on an EARLIER compat_report.json (no binaries needed): v1 reports carry full hook
    lists per module, hashes and file inventory. Output is the current schema, marked reanalysed_from."""
    if not isinstance(old, dict) or not str(old.get("tool", "")).startswith("groove compat_analyze/"):
        raise InputError("no es un compat_report.json de compat_analyze")
    rep = {"tool": TOOL, "reanalysed_from": old["tool"], "input": "informe previo (sin binarios)", "title": TITLE, "expected_build_id": BUILD_ID,
           "verified_on_hardware": False, "load_order_verified": False, "warnings": [], "files": {k: [{"path": e["path"], "bytes": e["bytes"], "sha256": e["sha256"]} for e in v]
           for k, v in old.get("files", {}).items()}, "modules": {}, "patches": old.get("patches", []), "conflicts": [], "info": [], "detail": False,
           "exefs_slots": [x for x in old.get("exefs_slots", []) if x in SLOT_ORDER or x.endswith(".npdm")],
           "presumed_init_order": old.get("presumed_init_order", [])}
    for x in old.get("exefs_slots", []):
        if x not in SLOT_ORDER and not x.endswith(".npdm"):
            rep["info"].append({"topic": "exefs", "detail": f"{x}: nombre que el cargador no usa (se ignora); no es un módulo"})
    for k in rep["files"]:
        for e in rep["files"][k]:
            parts = e["path"].split("/")
            if len(parts) > 3 and parts[:3] == ["atmosphere", "contents", TITLE] and parts[3] not in ("exefs", "romfs", "cheats", "romfs_metadata.bin"):
                msg = f"contents/{TITLE}/{parts[3]}: Atmosphère no la carga (sólo exefs/romfs/cheats)"
                if {"topic": "carpetas ignoradas", "detail": msg} not in rep["info"]: rep["info"].append({"topic": "carpetas ignoradas", "detail": msg})
    for e in rep["files"].get(f"atmosphere/contents/{TITLE}", []):
        if e["path"] == f"atmosphere/contents/{TITLE}/exefs/main.npdm": rep["info"].append(npdm_info(e["sha256"]))
    H = lambda xs: [int(x, 16) for x in (xs or [])]
    all_mounts = {}
    for slot, om in old.get("modules", {}).items():
        if slot not in SLOT_ORDER: continue
        m = {k: om[k] for k in ("slot", "sha256", "bytes", "format", "build_id", "module_name", "init_position_vs_subsdk4", "mount_names", "sd_paths", "svc",
                                "imports_by_area", "groove_engine", "error") if k in om}
        rep["modules"][slot] = m
        if om.get("error"): continue
        if slot == "main":
            known = KNOWN_MAINS.get(om["sha256"]); m["known"] = known[0] if known else "desconocido (main modificado o comprimido de otra forma)"
            m["build_id_matches"] = build_id_matches(om.get("build_id") or "")
            m["engine_sites_changed"] = om.get("engine_sites_changed", [])
            if not m["build_id_matches"]:
                rep["conflicts"].append({"severity": "ALTA", "source": "exefs/main", "what": "Build ID de main distinto: el motor no hace nada", "range": None,
                                         "engine_site": "-", "engine_off": "-", "category": "identidad", "kind": "identity", "confidence": "alta"})
            for name in m["engine_sites_changed"]:
                s0 = next(x for x in ENGINE_SITES if x["name"] == name)
                rep["conflicts"].append({"severity": severity_for(s0, "code"), "source": "exefs/main modificado", "what": "instrucciones distintas del main original en un sitio del motor",
                                         "range": [hex(s0["off"]), hex(s0["off"] + 8)], "engine_site": name, "engine_off": hex(s0["off"]), "category": s0["cat"], "kind": s0["kind"], "confidence": "alta"})
            if known: site_conflicts("exefs/main (" + known[0] + ")", known[1], "alta", rep["conflicts"])
            continue
        label = slot + (" (" + om["module_name"] + ")" if om.get("module_name") else "")
        if om.get("groove_engine"):
            rep["info"].append({"topic": "motor Groove existente", "detail": f"{label}: motor Groove (se sustituye temporalmente y se restaura byte a byte)"}); continue
        hi, med = H(om.get("hook_sites_high")), H(om.get("hook_sites_medium"))
        sail_used = {n: SYMBOL_MAP[n] for n in om.get("sail_symbol_lookups", {}) if n in SYMBOL_MAP}
        rev = {}
        for n, o in SYMBOL_MAP.items(): rev.setdefault(o, n)
        site_name = {x["off"]: x["name"] for x in ENGINE_SITES}
        m["hook_sites_high"] = [hex(o) for o in hi]; m["hook_sites_medium"] = [hex(o) for o in med]
        m["hook_sites_named"] = {hex(o): site_name.get(o) or ENGINE_CALLS.get(o) or rev.get(o) or ("init de Orochi (común a las 8 versiones)" if o == 0x50CBA0 else "") for o in sorted(set(hi) | set(med) | set(sail_used.values()))}
        hooked = set(hi) | set(med) | set(sail_used.values())
        hooked_calls = sorted(o for o in hooked if o in ENGINE_CALLS and o not in site_name)
        called = {SYMBOL_MAP.get(n) for n in om.get("main_functions_called_by_symbol", {})} | set(H(om.get("main_calls")))
        m["engine_called_functions_hooked"] = {hex(o): ENGINE_CALLS[o] for o in hooked_calls}
        m["engine_called_functions_also_called"] = {hex(o): ENGINE_CALLS[o] for o in sorted(o for o in called if o in ENGINE_CALLS)}
        site_conflicts(label, [(o, o + ENVELOPE, "hook/parche instalado por el módulo") for o in hi], "alta", rep["conflicts"])
        site_conflicts(label, [(o, o + ENVELOPE, "posible hook (offset pasado una vez como argumento)") for o in med], "media", rep["conflicts"])
        for o in hooked_calls: rep["conflicts"].append(hooked_call_conflict(label, o, o in hi))
        unknown = [hex(o) for o in sorted(hooked) if not m["hook_sites_named"].get(hex(o))]
        if unknown: rep["info"].append({"topic": "hooks sin nombre", "detail": f"{label}: {', '.join(unknown)} (no están en las tablas de símbolos ni son sitios del motor)"})
        if "orochi" in om:
            strs = ["=== Orochi Initialised! ==="]
            o2 = identify_orochi(hi, strs, [], sail_used.keys()); m["orochi"] = o2
            rep["info"].extend(orochi_semantics(slot, hooked, called))
        if "grooverec" in (om.get("mount_names") or []) or any("groove-recorder" in x for x in om.get("sd_paths") or []): m["recorder"] = True
        for mt in om.get("mount_names") or []:
            all_mounts.setdefault(mt, []).append(label)
            if mt == OUR_MOUNT:
                rep["conflicts"].append({"severity": "ALTA", "source": label, "what": f"usa el mismo nombre de montaje '{OUR_MOUNT}:' que el motor",
                                         "range": None, "engine_site": "-", "engine_off": "-", "category": "SD", "kind": "mount", "confidence": "alta"})
    for item in rep["patches"]:
        if item.get("build_id_matches") and item.get("ranges"):
            patch_crosscheck(item, [(int(o, 16), n) for o, n in item["ranges"]], rep["conflicts"], rep["info"])
    order = {"ALTA": 0, "MEDIA": 1, "BAJA": 2, "INFO": 3}
    seen, uniq = set(), []
    for c in rep["conflicts"]:
        k = (c["severity"], c["source"], c["what"], c["engine_site"], tuple(c["range"] or ()))
        if k not in seen: seen.add(k); uniq.append(c)
    rep["conflicts"] = sorted(uniq, key=lambda c: (order[c["severity"]], c["source"], c["engine_off"]))
    rep["summary"] = {k: sum(1 for c in rep["conflicts"] if c["severity"] == k) for k in order}
    rep["engine_sites_checked"] = len(ENGINE_SITES)
    rep["recorder_headers"] = old.get("recorder_headers", [])
    reclassify_by_source(rep)
    rep["missing_inventory"] = missing_inventory(rep)
    rep["missing_inventory"].insert(0, {"item": f"informe generado con {old['tool']}: sin hooks por símbolo Sail ni hashes por segmento",
                                        "how": "repetir con la versión actual y --detail"})
    return rep

def render_md(rep):
    L = ["# Informe de compatibilidad Groove Engine (análisis estático, NO validado en hardware)", "",
         f"Herramienta `{rep['tool']}` · título `{rep['title']}` · build esperado `{rep['expected_build_id']}`", "",
         "Resumen: " + ", ".join(f"{k}={v}" for k, v in rep["summary"].items()), "",
         "Slots exefs: " + ", ".join(rep["exefs_slots"]) + "  ·  orden de inicialización presunto: " + " → ".join(rep["presumed_init_order"]), "",
         "## Conflictos", "", "| Severidad | Origen | Qué | Rango | Sitio del motor | Categoría | Confianza |", "|---|---|---|---|---|---|---|"]
    for c in rep["conflicts"]:
        rng = "-" if not c["range"] else f"{c['range'][0]}–{c['range'][1]}"
        L.append(f"| {c['severity']} | {c['source']} | {c['what']} | {rng} | {c['engine_site']} {c['engine_off']} | {c['category']} | {c['confidence']} |")
    L += ["", "## Módulos", ""]
    for slot, m in rep["modules"].items():
        L.append(f"- **{slot}** `{m['sha256'][:16]}…` {m.get('format','?')} nombre=`{m.get('module_name')}` build=`{(m.get('build_id') or '')[:16]}`"
                 + (f" · Orochi≈{m['orochi']['closest_public_commit']} (exacto={m['orochi']['exact']})" if m.get("orochi") else "")
                 + (f" · main conocido: {m.get('known')}" if slot == "main" else "")
                 + (f" · hooks(alta)={len(m.get('hook_sites_high', []))} montajes={m.get('mount_names')}" if slot != "main" else ""))
    for slot, m in rep["modules"].items():
        o = m.get("orochi")
        if o:
            L += ["", f"## Orochi en {slot}", "", f"Más cercana: `{o['closest_public_commit']}` ({o['date']}) · exacta={o['exact']} · faltan={o['missing']} · extra={o['extra_in_binary']} · movidos={o['possibly_moved']}",
                  f"Hooks por símbolo: {o['symbol_hooks']} (faltan {o['symbol_hooks_missing']}, extra {o['symbol_hooks_extra']})", "",
                  "| Commit | Fecha | Coinciden | Faltan | Extra |", "|---|---|---|---|---|"]
            L += [f"| {v['commit']} | {v['date']} | {v['matched']}/{v['of']} | {len(v['missing'])} | {len(v['extra'])} |" for v in o["per_version"]]
        if m.get("engine_called_functions_hooked") or m.get("engine_called_functions_also_called"):
            L += ["", f"Funciones que el motor llama: enganchadas por {slot}: {m.get('engine_called_functions_hooked')}; también llamadas: {m.get('engine_called_functions_also_called')}"]
    L += ["", "## Falta en el inventario", ""] + [f"- {x['item']} → {x['how']}" for x in rep["missing_inventory"]]
    L += ["", "## Información", ""] + [f"- {i['topic']}: {i['detail']}" for i in rep["info"]]
    L += ["", "## Avisos", ""] + [f"- {w}" for w in rep["warnings"]]
    L += ["", "Nada de este informe certifica compatibilidad: `verified_on_hardware=false`, `load_order_verified=false`."]
    return "\n".join(L) + "\n"

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("copy", type=Path, nargs="?", help="raíz de la COPIA de la SD en el PC (contiene atmosphere/)")
    ap.add_argument("--reanalyze", type=Path, help="en vez de una copia: un compat_report.json anterior (re-cruza sus listas con la lógica actual)")
    ap.add_argument("--out", type=Path, required=True, help="carpeta NUEVA fuera de la copia")
    ap.add_argument("--reference-main", type=Path, help="opcional: main original (NSO/ELF/imagen plana) para diferenciar un main modificado")
    ap.add_argument("--detail", action="store_true", help="añade por módulo hashes por segmento, imports y todas las referencias a main (sigue sin bytes)")
    a = ap.parse_args(argv)
    try:
        if bool(a.copy) == bool(a.reanalyze): raise InputError("indica la copia o --reanalyze <compat_report.json>, no ambos")
        out = check_output(a.out, [a.copy, a.reference_main.parent if a.reference_main else None])
        if a.reanalyze:
            try: old = json.loads(a.reanalyze.read_text("utf-8"))
            except (OSError, ValueError) as e: raise InputError(f"no se puede leer el informe: {e}")
            rep = reanalyze(old)
        else:
            rep = analyze(a.copy, a.reference_main, a.detail)
    except InputError as e:
        print("ERROR:", e, file=sys.stderr); return 2
    out.mkdir(parents=True, exist_ok=True)
    for name, text in (("compat_report.json", json.dumps(rep, indent=1, ensure_ascii=False) + "\n"), ("compat_report.md", render_md(rep))):
        fd = os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(text)
    print(f"Informe: {out/'compat_report.md'} y compat_report.json · " + ", ".join(f"{k}={v}" for k, v in rep["summary"].items()))
    print("Envía SOLO compat_report.json (y si quieres el .md). No envíes módulos, main, IPS ni partidas.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
