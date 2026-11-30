#!/usr/bin/env python3
"""Host-side Groove SPR structure parser and synthetic fixture builder.

The layouts come from the original reader in main 03FF4A3B (relocate 0x500760
and the accessor family at 0x4F2B10-0x4F3340). This module never requires a
game asset: tests build a synthetic SPR in memory. When the user passes their
own legal .spr at runtime, the same parser dumps structure, counts, timing
and transform maths — never raw texture or image bytes.
"""
from __future__ import annotations

import json
import math
import struct
from typing import Any, Dict, List, Optional, Sequence, Tuple

HEADER_WORDS = 14
PTR_COUNT = 27
PTRS_OFF = 0x38
MIN_SIZE = 0x110

# Runtime flag written by relocate 0x500760 into word 0.
RELOCATED_BIT = 1

# Sentinel rectangle used for "no atlas tile" (same tuple as empty bg.spr
# placeholders). Field 0 is signed: -43 == 0xFFFFFFD5.
DUMMY_RECT = (-43, 6, 37, 37)

# Name table 3 (animation clips such as Jump) as used by 0x4F3340 / 0x4F37E0.
ANIM_COUNT_OFF = 0x2C
ANIM_DIR_PTR = 21
ANIM_POOL_PTR = 22

# key+8 enum. The official clip tick (0x4FAE30 / 0x4FB2C0) never loads this
# field: it is strictly hold/step on key *duration*. -1 is the common hold
# value on pose tracks. 0, 1, 2 and 3 occur in the file but are not applied
# by that player. A different runtime tween at 0x4F8EC0 uses quadratic vs
# powf and is not this enum.
INTERP_HOLD = -1
INTERP_STORED = (-1, 0, 1, 2, 3)


def _u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def _i32(data: bytes, off: int) -> int:
    return struct.unpack_from("<i", data, off)[0]


def _u64(data: bytes, off: int) -> int:
    return struct.unpack_from("<Q", data, off)[0]


def _f32(data: bytes, off: int) -> float:
    return struct.unpack_from("<f", data, off)[0]


def is_dummy_rect(rect: Sequence[int]) -> bool:
    return tuple(rect) == DUMMY_RECT or (len(rect) >= 1 and rect[0] < 0 and tuple(rect) == DUMMY_RECT)


class SprError(ValueError):
    pass


class SprFile:
    def __init__(self, data: bytes, *, relocated: bool = False):
        if len(data) < MIN_SIZE:
            raise SprError("SPR is shorter than the 0x110 directory")
        self.data = data
        self.header = list(struct.unpack_from("<14I", data, 0))
        self.ptrs = [_u64(data, PTRS_OFF + i * 8) for i in range(PTR_COUNT)]
        self.relocated = bool(self.header[0] & RELOCATED_BIT) or relocated
        if self.relocated:
            raise SprError("refusing a already-relocated buffer; parse the file image")

    @property
    def flags(self) -> int:
        return self.header[0]

    def _span(self, start_ptr: int, count: int, stride: int, end_limit: Optional[int] = None) -> Tuple[int, int]:
        start = start_ptr
        end = start + count * stride
        if start < 0 or end > len(self.data) or (end_limit is not None and end > end_limit):
            raise SprError("table 0x%x count %d stride %d is out of range" % (start, count, stride))
        return start, end

    def rects(self) -> List[Dict[str, Any]]:
        count = self.header[1]
        start, _ = self._span(self.ptrs[0], count, 16)
        out = []
        for i in range(count):
            r = struct.unpack_from("<4i", self.data, start + i * 16)
            out.append({"index": i, "x": r[0], "y": r[1], "w": r[2], "h": r[3],
                        "dummy_sentinel": r == DUMMY_RECT or r[0] < 0 and r == DUMMY_RECT})
            if r[0] < 0 and r != DUMMY_RECT:
                out[-1]["dummy_sentinel"] = False
                out[-1]["negative_x_unclassified"] = True
        return out

    def sprites(self) -> List[Dict[str, Any]]:
        count = self.header[2]
        start, _ = self._span(self.ptrs[1], count, 60)
        out = []
        nrect = self.header[1]
        for i in range(count):
            off = start + i * 60
            words = struct.unpack_from("<15i", self.data, off)
            flts = struct.unpack_from("<15f", self.data, off)
            rec = {
                "index": i,
                "rect_index": words[0],
                "f1": flts[1],
                "f2": flts[2],
                "rotation_rad": flts[3],
                "x": flts[4],
                "y": flts[5],
                "w6": words[6],
                "w7": words[7],
                "w8": words[8],
                "f9": flts[9],
                "w10": words[10],
                "w11": words[11],
                "w12": words[12],
                "w13": words[13],
                "w14": words[14],
            }
            if 0 <= words[0] < nrect:
                r = struct.unpack_from("<4i", self.data, self.ptrs[0] + words[0] * 16)
                rec["rect_is_dummy_sentinel"] = r == DUMMY_RECT
            out.append(rec)
        return out

    def groups(self) -> List[Dict[str, Any]]:
        count = self.header[3]
        start, _ = self._span(self.ptrs[2], count, 8)
        out = []
        nspr = self.header[2]
        for i in range(count):
            first, n = struct.unpack_from("<ii", self.data, start + i * 8)
            rec = {"index": i, "sprite_start": first, "sprite_count": n}
            if first < 0 or n < 0 or first + n > nspr:
                rec["out_of_range"] = True
            out.append(rec)
        return out

    def keyframes(self) -> List[Dict[str, Any]]:
        count = self.header[4]
        start, _ = self._span(self.ptrs[3], count, 36)
        out = []
        ng = self.header[3]
        for i in range(count):
            off = start + i * 36
            ints = struct.unpack_from("<9i", self.data, off)
            flts = struct.unpack_from("<9f", self.data, off)
            rec = {
                "index": i,
                "group_index": ints[0],
                "duration": flts[1],
                # "time" kept as an alias of the raw f32; it is a duration, not
                # an absolute timestamp (0x4FAE30: local_clock += dt; compare
                # against this field; on overflow subtract and advance).
                "time": flts[1],
                "interp": ints[2],
                "w3": ints[3],
                "value": flts[4],
                "w5": ints[5],
                "w6": ints[6],
                "w7": ints[7],
                "w8": ints[8],
            }
            if not (0 <= ints[0] < ng):
                rec["group_out_of_range"] = True
            rec["interp_role"] = "hold_step" if ints[2] == INTERP_HOLD else "stored_unused_by_0x4FAE30"
            out.append(rec)
        return out

    def rec20(self) -> List[Dict[str, Any]]:
        count = self.header[5]
        start, _ = self._span(self.ptrs[4], count, 20)
        out = []
        for i in range(count):
            words = struct.unpack_from("<5i", self.data, start + i * 20)
            rec = {
                "index": i,
                "ref0": words[0],
                "ref1": words[1],
                "count": words[2],
                "w3": words[3],
                "mode": words[4],
                # 0x4F3DE0: mode 0 = ref1 as a direct index (ref1 == -1 → none);
                # mode 1 = ref1 into a name/id table (spr+0x78); mode 2 = ref1
                # into the baked 0x30-byte object table. w3 is 0 in the RING
                # sample. count is almost always 1.
                "w0": words[0],
                "w1": words[1],
                "w2": words[2],
                "w4": words[4],
            }
            rec["mode_name"] = {0: "direct", 1: "name_table", 2: "baked_object"}.get(words[4], "unknown")
            out.append(rec)
        return out

    def links(self) -> List[Dict[str, Any]]:
        count = self.header[6]
        start, _ = self._span(self.ptrs[5], count, 12)
        out = []
        nch = self.header[7]
        nnames = self.header[11]
        for i in range(count):
            name_i, ch_i, flags = struct.unpack_from("<3I", self.data, start + i * 12)
            rec = {"index": i, "name_index": name_i, "channel_index": ch_i, "flags": flags}
            if name_i >= nnames or ch_i >= nch:
                rec["out_of_range"] = True
            out.append(rec)
        return out

    def channels(self) -> List[Dict[str, Any]]:
        count = self.header[7]
        start, _ = self._span(self.ptrs[6], count, 112)
        out = []
        nkf = self.header[4]
        n20 = self.header[5]
        nlink = self.header[6]
        for i in range(count):
            off = start + i * 112
            words = struct.unpack_from("<28i", self.data, off)
            flts = struct.unpack_from("<28f", self.data, off)
            nxt = words[5]
            if nxt < 0:
                policy = "one_shot"
            elif nxt == i:
                policy = "loop"
            elif 0 <= nxt < count:
                policy = "chain"
            else:
                policy = "invalid"
            rec = {
                "index": i,
                "kf0_start": words[0],
                "kf0_count": words[1],
                # word2/3 are a span of the 20-byte table (0x4FBC60 / 0x4F2B70),
                # not a second keyframe track.
                "rec20_start": words[2],
                "rec20_count": words[3],
                "duration": flts[4],
                # word5 is the next channel index used when the key duration
                # sum is consumed (0x4FAE30). -1 stops; self index loops;
                # any other in-range index chains.
                "next_channel": nxt,
                "chain_policy": policy,
                "w6": words[6],
                "flag_word23": words[23],
                "link_start": words[26],
                "link_count": words[27],
                "unused_minus1_7_15": all(w == -1 for w in words[7:16]),
                "w20_as_float": flts[20],
            }
            if words[1] < 0 or words[0] < 0 or words[0] + words[1] > nkf:
                rec["kf0_out_of_range"] = True
            if words[3] and not (0 <= words[2] and words[2] + words[3] <= n20):
                rec["rec20_span_out_of_range"] = True
            if words[27] and not (0 <= words[26] and words[26] + words[27] <= nlink):
                rec["link_span_out_of_range"] = True
            out.append(rec)
        return out

    def anim_names(self) -> List[str]:
        count = self.header[11]
        dir_off = self.ptrs[ANIM_DIR_PTR]
        pool_off = self.ptrs[ANIM_POOL_PTR]
        if count == 0:
            return []
        if dir_off + count * 2 > len(self.data) or pool_off >= len(self.data):
            raise SprError("animation name directory is out of range")
        names = []
        pool = self.data[pool_off:]
        for i in range(count):
            rel = struct.unpack_from("<H", self.data, dir_off + i * 2)[0]
            if rel == 0xFFFF:
                names.append("")
                continue
            stop = pool.find(b"\0", rel)
            if stop < 0:
                raise SprError("animation name %d is not NUL-terminated" % i)
            raw = pool[rel:stop]
            if not all(32 <= b < 127 for b in raw):
                raise SprError("animation name %d is not printable ASCII" % i)
            names.append(raw.decode("ascii"))
        return names

    def find_anim(self, name: str) -> int:
        try:
            return self.anim_names().index(name)
        except ValueError:
            return -1

    def clip(self, name: str) -> Dict[str, Any]:
        names = self.anim_names()
        try:
            ordinal = names.index(name)
        except ValueError:
            raise SprError("animation %r is not in name table 3" % name)
        channels = self.channels()
        keyframes = self.keyframes()
        groups = self.groups()
        sprites = self.sprites()
        rec20 = self.rec20()
        used = [lnk for lnk in self.links() if lnk["name_index"] == ordinal]
        parts = []
        for lnk in used:
            start_ci = lnk["channel_index"]
            chain = _walk_channel_chain(channels, start_ci)
            parts.append({
                "link_index": lnk["index"],
                "link_flags": lnk["flags"],
                "start_channel": start_ci,
                "chain": chain,
                "channel": channels[start_ci],
                "channels": [
                    _expand_channel(channels[ci], keyframes, groups, sprites, rec20)
                    for ci in chain
                ],
                "tracks": [
                    _expand_track("kf0", channels[start_ci]["kf0_start"],
                                  channels[start_ci]["kf0_count"],
                                  keyframes, groups, sprites),
                ],
            })
        return {"name": name, "ordinal": ordinal, "parts": parts}

    def summary(self) -> Dict[str, Any]:
        rects = self.rects()
        dummy = [r for r in rects if r.get("dummy_sentinel")]
        unclassified = [r for r in rects if r.get("negative_x_unclassified")]
        names = self.anim_names()
        return {
            "byte_length": len(self.data),
            "header": self.header,
            "pointers": self.ptrs,
            "counts": {
                "rects": self.header[1],
                "sprites_60": self.header[2],
                "groups_8": self.header[3],
                "keyframes_36": self.header[4],
                "rec20": self.header[5],
                "links_12": self.header[6],
                "channels_112": self.header[7],
                "anim_names": self.header[11],
            },
            "anim_names": names,
            "has_idle": "Idle" in names or "idle" in names,
            "rect_negative_x": {
                "count": sum(1 for r in rects if r["x"] < 0),
                "dummy_sentinel_count": len(dummy),
                "unclassified_count": len(unclassified),
                "dummy_tuple": list(DUMMY_RECT),
            },
        }

    def sanitize_clip(self, name: str) -> Dict[str, Any]:
        """Structure, counts, timing and transform maths. No asset bytes."""
        clip = self.clip(name)
        return json.loads(json.dumps(clip, default=_json_clean))


def _walk_channel_chain(channels: Sequence[Dict[str, Any]], start: int, limit: int = 64) -> List[int]:
    out: List[int] = []
    seen = set()
    ci = start
    n = len(channels)
    while 0 <= ci < n and ci not in seen and len(out) < limit:
        seen.add(ci)
        out.append(ci)
        nxt = channels[ci]["next_channel"]
        if nxt < 0 or nxt == ci:
            break
        ci = nxt
    return out


def _expand_channel(ch, keyframes, groups, sprites, rec20) -> Dict[str, Any]:
    rec = dict(ch)
    rec["track"] = _expand_track("kf0", ch["kf0_start"], ch["kf0_count"], keyframes, groups, sprites)
    rs, rc = ch["rec20_start"], ch["rec20_count"]
    rec["rec20"] = rec20[rs:rs + rc] if rc and 0 <= rs else []
    return rec


def _expand_track(label: str, start: int, count: int, keyframes, groups, sprites) -> Dict[str, Any]:
    keys = []
    acc = 0.0
    for kf in keyframes[start:start + count]:
        entry = dict(kf)
        entry["start_time"] = acc
        entry["end_time"] = acc + kf["duration"]
        acc += kf["duration"]
        gi = kf["group_index"]
        if 0 <= gi < len(groups) and not groups[gi].get("out_of_range"):
            g = groups[gi]
            entry["sprites"] = sprites[g["sprite_start"]:g["sprite_start"] + g["sprite_count"]]
        keys.append(entry)
    return {
        "label": label,
        "start": start,
        "count": count,
        "duration_sum": acc,
        "field_is_duration": True,
        "keys": keys,
    }


def _json_clean(obj: Any) -> Any:
    if isinstance(obj, float):
        if not math.isfinite(obj):
            return None
    raise TypeError(type(obj))


# ---------------------------------------------------------------------------
# Synthetic fixture (no game art)
# ---------------------------------------------------------------------------

def build_synthetic_jump() -> bytes:
    """A minimal well-formed SPR that contains a clip named Jump.

    Layout (all counts exact, 8-byte padding between implicit tables):
      rects: dummy sentinel + one 20x20 tile at (10, 10)
      sprites: dummy-ref (identity) + visible sprite with x=-12.5, y=3, rot=0
      groups: [dummy], [visible]
      keyframes: duration 6 hold dummy; duration 6 (interp stored 1) visible
      one 112-byte channel, duration 12.0, next_channel = 0 (loop), rec20 span (0,1)
      one 12-byte link, name "Jump"
    """
    rects = [DUMMY_RECT, (10, 10, 20, 20)]
    # 15 words: rect, 5 floats (f1,f2,rot,x,y), then w6..w14
    def pack_sprite(rect_i, f1, f2, rot, x, y, w8=255):
        words = [0] * 15
        words[0] = rect_i
        packed = bytearray(60)
        struct.pack_into("<i", packed, 0, rect_i)
        struct.pack_into("<5f", packed, 4, f1, f2, rot, x, y)
        struct.pack_into("<3i", packed, 24, -1, -1, w8)
        struct.pack_into("<f", packed, 36, 1.0)
        struct.pack_into("<4i", packed, 40, 0, -1, 0, -1)
        struct.pack_into("<i", packed, 56, -1)
        return bytes(packed)

    sprites = [
        pack_sprite(0, 1.0, 1.0, 0.0, 0.0, 0.0),
        pack_sprite(1, 1.0, 1.0, 0.0, -12.5, 3.0),
    ]
    groups = [(0, 1), (1, 1)]  # dummy, visible

    def pack_kf(group, time, interp, value):
        buf = bytearray(36)
        struct.pack_into("<i", buf, 0, group)
        struct.pack_into("<f", buf, 4, time)
        struct.pack_into("<i", buf, 8, interp)
        struct.pack_into("<i", buf, 12, 0)
        struct.pack_into("<f", buf, 16, value)
        struct.pack_into("<4i", buf, 20, 0, -1, 0, -1)
        return bytes(buf)

    keyframes = [
        pack_kf(0, 6.0, INTERP_HOLD, 0.0),
        pack_kf(1, 6.0, 1, 1.0),
    ]
    rec20 = [struct.pack("<5i", 0, -1, 1, 0, 0)]
    links = [struct.pack("<3I", 0, 0, 0)]  # name 0 = Jump, channel 0

    def pack_channel(kf0_start, kf0_count, rec20_start, rec20_count, duration, next_channel=0):
        words = [-1] * 28
        words[0] = kf0_start
        words[1] = kf0_count
        words[2] = rec20_start
        words[3] = rec20_count
        buf = bytearray(112)
        for i, w in enumerate(words):
            struct.pack_into("<i", buf, i * 4, w)
        struct.pack_into("<f", buf, 16, duration)
        struct.pack_into("<i", buf, 20, next_channel)
        struct.pack_into("<i", buf, 24, 1)          # w6 observed always 1
        for i in range(7, 16):
            struct.pack_into("<i", buf, i * 4, -1)
        for i in range(16, 20):
            struct.pack_into("<i", buf, i * 4, 0)
        struct.pack_into("<f", buf, 80, 1.0)        # w20
        struct.pack_into("<i", buf, 92, 0x10)       # flag word 23, as in RING Jump
        struct.pack_into("<i", buf, 96, -1)
        struct.pack_into("<i", buf, 100, -1)
        struct.pack_into("<i", buf, 104, 0)         # link start
        struct.pack_into("<i", buf, 108, 0)         # link count 0 (lookup 0x4F3D90 unused)
        return bytes(buf)

    channels = [pack_channel(0, 2, 0, 1, 12.0, 0)]  # next=0 → loop
    names = ["Jump"]

    return _assemble(
        rects, sprites, groups, keyframes, rec20, links, channels, names
    )


def _align(n: int, k: int = 8) -> int:
    return (n + (k - 1)) & ~(k - 1)


def _assemble(rects, sprites, groups, keyframes, rec20, links, channels, names) -> bytes:
    # Place tables in pointer order, padding to 8 bytes between them.
    chunks = {}  # ptr index -> bytes
    # 0: rects, 1: sprites (starts at end of rects; 60-byte table lives in the
    # gap before groups). We store that by giving ptrs[1] = end of rects and
    # ptrs[2] = start of groups after sprites+pad.
    body_order = []  # list of (ptr_index or 'gap', payload)

    def pad_to(buf: bytearray, align: int = 8) -> None:
        while len(buf) % align:
            buf.append(0)

    header = bytearray(MIN_SIZE)  # filled later
    payload = bytearray()

    def place(blob: bytes) -> int:
        pad_to(payload, 8)
        off = MIN_SIZE + len(payload)
        payload.extend(blob)
        return off

    rect_blob = b"".join(struct.pack("<4i", *r) for r in rects)
    off_rects = place(rect_blob)
    # sprites immediately follow (relocate/reader use ptrs[1] as start)
    # no forced pad so start can equal end of rects
    off_sprites = MIN_SIZE + len(payload)
    for s in sprites:
        payload.extend(s)
    off_groups = place(b"".join(struct.pack("<ii", *g) for g in groups))
    off_kf = place(b"".join(keyframes))
    off_r20 = place(b"".join(rec20) if rec20 else b"\x00" * 20)
    off_links = place(b"".join(links))
    off_ch = place(b"".join(channels))
    # leftover pointers: palette / name tables / unused
    # name directory + pool at ptrs 21/22
    dir_blob = bytearray()
    pool = bytearray()
    for name in names:
        dir_blob.extend(struct.pack("<H", len(pool)))
        pool.extend(name.encode("ascii") + b"\0")
    off_dir = place(bytes(dir_blob))
    off_pool = place(bytes(pool))
    # palettes etc. can share the pool start (counts for those tables are 0 or 1)
    off_tail = off_pool

    ptrs = [0] * PTR_COUNT
    ptrs[0] = off_rects
    ptrs[1] = off_sprites
    ptrs[2] = off_groups
    ptrs[3] = off_kf
    ptrs[4] = off_r20
    ptrs[5] = off_links
    ptrs[6] = off_ch
    for i in range(7, 21):
        ptrs[i] = off_tail
    ptrs[21] = off_dir
    ptrs[22] = off_pool
    for i in range(23, 27):
        ptrs[i] = off_tail

    header_words = [0] * 14
    header_words[1] = len(rects)
    header_words[2] = len(sprites)
    header_words[3] = len(groups)
    header_words[4] = len(keyframes)
    header_words[5] = max(len(rec20), 1) if rec20 else 1
    header_words[6] = len(links)
    header_words[7] = len(channels)
    header_words[11] = len(names)

    buf = bytearray(MIN_SIZE + len(payload))
    struct.pack_into("<14I", buf, 0, *header_words)
    for i, p in enumerate(ptrs):
        struct.pack_into("<Q", buf, PTRS_OFF + i * 8, p)
    buf[MIN_SIZE:] = payload
    return bytes(buf)


def play_at(channels_ex: Sequence[Dict[str, Any]], start_ci: int, t: float,
            max_hops: int = 1024) -> Dict[str, Any]:
    """Hold/step playback matching 0x4FAE30.

    ``t`` is in the same units as key/channel durations. The clock is compared
    against each key's *duration*; on overflow the remainder is applied to the
    next key. After the last key, next_channel < 0 stops, next == self loops,
    and any other index chains. No easing is applied: interp is reported as
    stored only.
    """
    if t < 0:
        t = 0.0
    ci = start_ci
    remaining = float(t)
    hops = 0
    loops = 0
    by_idx = {ch["index"]: ch for ch in channels_ex} if channels_ex and "index" in channels_ex[0] else {
        i: ch for i, ch in enumerate(channels_ex)
    }
    while hops < max_hops:
        hops += 1
        ch = by_idx.get(ci)
        if ch is None:
            return {"t": t, "channel_index": ci, "stopped": True, "reason": "missing_channel",
                    "loops": loops, "hops": hops, "key": None, "playback": "hold_step"}
        track = ch.get("track") or ch.get("tracks", [None])[0]
        keys = (track or {}).get("keys") or []
        for key in keys:
            dur = float(key.get("duration", key.get("time", 0.0)))
            if remaining < dur:
                return {
                    "t": t,
                    "channel_index": ci,
                    "chain_policy": ch.get("chain_policy"),
                    "local_time": remaining,
                    "key": key,
                    "group_index": key.get("group_index"),
                    "interp_stored": key.get("interp"),
                    "playback": "hold_step",
                    "stopped": False,
                    "looped": loops > 0,
                    "loops": loops,
                    "hops": hops,
                }
            remaining -= dur
        nxt = ch.get("next_channel", -1)
        if nxt < 0:
            last = keys[-1] if keys else None
            return {
                "t": t,
                "channel_index": ci,
                "chain_policy": "one_shot",
                "local_time": remaining,
                "key": last,
                "group_index": None if last is None else last.get("group_index"),
                "interp_stored": None if last is None else last.get("interp"),
                "playback": "hold_step",
                "stopped": True,
                "ended": True,
                "looped": loops > 0,
                "loops": loops,
                "hops": hops,
            }
        if nxt == ci:
            total = float(ch.get("duration") or (track or {}).get("duration_sum") or 0.0)
            if total <= 0:
                return {"t": t, "channel_index": ci, "stopped": True, "reason": "zero_loop",
                        "loops": loops, "hops": hops, "key": keys[0] if keys else None,
                        "playback": "hold_step"}
            loops += 1
            # remainder already in ``remaining``; stay on this channel
            continue
        ci = nxt
    return {"t": t, "channel_index": ci, "stopped": True, "reason": "hop_limit",
            "loops": loops, "hops": hops, "key": None, "playback": "hold_step"}


def sample_clip(clip: Dict[str, Any], times: Sequence[float]) -> List[Dict[str, Any]]:
    """Hold/step samples of each named part, following chain/loop.

    Does not invent easing for interp 1/2/0/3: the official tick is step.
    """
    samples = []
    for t in times:
        item = {"t": t, "parts": []}
        for part in clip["parts"]:
            expanded = part.get("channels")
            if not expanded:
                # fall back to the named channel only
                ch = dict(part["channel"])
                if part.get("tracks"):
                    ch["track"] = part["tracks"][0]
                expanded = [ch]
            ev = play_at(expanded, part.get("start_channel", part["channel"]["index"]), t)
            ev_pub = dict(ev)
            # drop full sprite lists from the top-level key? keep them: they are
            # already sanitized numeric transforms, no pixels.
            item["parts"].append(ev_pub)
        samples.append(item)
    return samples


def part_matrix(sx: float, sy: float, rot: float, tx: float, ty: float) -> List[float]:
    """Local matrix of one 60-byte sprite part, as built by 0x4F4950 (axis 'z').

    Fields of the part record: +4 sx, +8 sy, +0xC rot (radians), +0x10 tx,
    +0x14 ty. The atlas rect is centred on the part origin (half extents
    w/2, h/2), so the pivot is the rect centre. Returns 12 floats in the
    native layout: four columns of three (x, y, z), i.e.
    col0 = (c*sx, s*sx, 0), col1 = (-s*sy, c*sy, 0), col2 = (0, 0, 1),
    col3 = (tx, ty, 0). Equivalent to T(tx, ty) * R(rot) * S(sx, sy) applied
    to column vectors.
    """
    import math
    if rot == 0.0:
        c, s = 1.0, 0.0
    else:
        c, s = math.cos(rot), math.sin(rot)
    return [c * sx, s * sx, 0.0, -s * sy, c * sy, 0.0, 0.0, 0.0, 1.0, tx, ty, 0.0]


def apply_matrix(m: Sequence[float], x: float, y: float) -> Tuple[float, float]:
    """Transform a 2D point with a 12-float column-major 4x3 matrix."""
    return (m[0] * x + m[3] * y + m[9], m[1] * x + m[4] * y + m[10])


def identity_matrix() -> List[float]:
    return [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]


def mul_matrix(a: Sequence[float], b: Sequence[float]) -> List[float]:
    """Native 0x4F1470(A, B, out): out = B·A (A applied first, column vectors)."""
    def col(m, j):
        return (m[j * 3], m[j * 3 + 1], m[j * 3 + 2])

    def mul3(m, x, y, z):
        return (
            m[0] * x + m[3] * y + m[6] * z,
            m[1] * x + m[4] * y + m[7] * z,
            m[2] * x + m[5] * y + m[8] * z,
        )

    out: List[float] = []
    for j in range(3):
        x, y, z = col(a, j)
        cx, cy, cz = mul3(b, x, y, z)
        out.extend((cx, cy, cz))
    # translation: B * (A.t, 1)
    tx, ty, tz = col(a, 3)
    cx, cy, cz = mul3(b, tx, ty, tz)
    out.extend((cx + b[9], cy + b[10], cz + b[11]))
    return out


def compose_world(*mats: Sequence[float]) -> List[float]:
    """Left-fold with 0x4F1470: each matrix is applied after the accumulator.

    mul_matrix(A, B) = B·A, so compose_world(A, B, C) = C·B·A (A first).
    With identity parents this equals the last (part) matrix. It is *not*
    the official 0x4F6EE0 slot walk: slots 1, 2 and the local node are
    right-multiplied (applied first). Use compose_world_slots for that.
    """
    w = identity_matrix()
    for m in mats:
        w = mul_matrix(w, m)
    return w


def compose_world_slots(root: Sequence[float], local: Sequence[float],
                        slot0: Optional[Sequence[float]] = None,
                        slot1: Optional[Sequence[float]] = None,
                        slot2: Optional[Sequence[float]] = None,
                        plus88: Optional[Sequence[float]] = None) -> List[float]:
    """Official 0x4F6EE0 operand order. 0x4F4FE0(out, A, B) writes B·A.

    W := rebuild(mgr+0x2878)          # root
    if slot0 (obj+0x128): W := slot0 · W    # applied after
    if slot1 (obj+0x130): W := W · slot1    # applied first
    W := W · rebuild(obj+8)                 # local first
    if slot2 (obj+0x138): W := W · slot2    # applied first
    W := rebuild(obj+0x88) · W              # +0x88 applied after
    """
    w = list(root)
    if slot0 is not None:
        w = mul_matrix(w, slot0)
    if slot1 is not None:
        w = mul_matrix(slot1, w)
    w = mul_matrix(local, w)
    if slot2 is not None:
        w = mul_matrix(slot2, w)
    if plus88 is not None:
        w = mul_matrix(w, plus88)
    return w


def local_corners(width: float, height: float) -> List[Tuple[float, float]]:
    """Axis-aligned corners around the part origin (rect centre), no Y flip.

    Order: BL, BR, TR, TL in local (x right, y as stored). Official vfunc
    0xA8 winding was not traced; these are the hit-test half-extents.
    """
    hw, hh = width * 0.5, height * 0.5
    return [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]


def world_quad(sx: float, sy: float, rot: float, tx: float, ty: float,
               width: float, height: float,
               parents: Sequence[Sequence[float]] = ()) -> Dict[str, Any]:
    """World vertices of one part, parents applied before the local TRS."""
    local = part_matrix(sx, sy, rot, tx, ty)
    world = compose_world(*(list(parents) + [local]))
    verts = [apply_matrix(world, x, y) for x, y in local_corners(width, height)]
    return {
        "local_matrix": local,
        "world_matrix": world,
        "corners": [{"x": x, "y": y} for x, y in verts],
    }


def uv_atlas(rect: Dict[str, Any]) -> Dict[str, Any]:
    """Atlas UV box as stored (Y+ down in the atlas). No CPU-side V flip.

    0x4F5320 / 0x4F5440 pass (x, y, w, h) unchanged to vfunc 0xA8
    (scvtf of the stored ints). A secondary UV matrix at the runtime
    object (+0x288, 0x4FF6C4) adds translation (cx, -cy) with
    cx=x+w/2, cy=y+h/2. 0x4FE5F0 may also scale that UV matrix by
    (sx, -sy) when 0x4F5B30 texture flags differ, and negate the
    texture height when composing it. Those are UV-matrix ops, not a
    CPU flip of the atlas box or of world (tx, ty).
    """
    x, y, w, h = float(rect["x"]), float(rect["y"]), float(rect["w"]), float(rect["h"])
    return {
        "x": x, "y": y, "w": w, "h": h,
        "u0": x, "v0": y, "u1": x + w, "v1": y + h,
        "atlas_centre": {"x": x + w * 0.5, "y": y + h * 0.5},
        "uv_matrix_translation": {"x": x + w * 0.5, "y": -(y + h * 0.5)},
    }


def compose_sprite_layer(sprite: Dict[str, Any], rect: Dict[str, Any],
                         *, draw_index: int,
                         parents: Sequence[Sequence[float]] = ()) -> Dict[str, Any]:
    """Sanitized one-layer trace: TRS, UV, world quad, no pixels."""
    q = world_quad(sprite["f1"], sprite["f2"], sprite["rotation_rad"],
                   sprite["x"], sprite["y"], float(rect["w"]), float(rect["h"]),
                   parents)
    return {
        "draw_index": draw_index,
        "sprite_index": sprite.get("index"),
        "rect_index": sprite.get("rect_index"),
        "dummy": bool(rect.get("dummy_sentinel") or sprite.get("rect_is_dummy_sentinel")),
        "sx": sprite["f1"],
        "sy": sprite["f2"],
        "rot": sprite["rotation_rad"],
        "tx": sprite["x"],
        "ty": sprite["y"],
        "w": rect["w"],
        "h": rect["h"],
        "w6": sprite.get("w6"),
        "w8": sprite.get("w8"),
        "uv": uv_atlas(rect),
        **q,
    }
