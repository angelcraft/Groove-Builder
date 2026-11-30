#!/usr/bin/env python3
"""Synthetic SPR tests that need no game assets.

    python3 tests/emulation/test_spr_harness.py
    GE_MAIN_IMG=/private/main.img python3 tests/emulation/test_spr_harness.py
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from spr_parse import (  # noqa: E402
    DUMMY_RECT, SprError, SprFile, apply_matrix, build_synthetic_jump, part_matrix, play_at, sample_clip,
)


class SyntheticSprTests(unittest.TestCase):
    def setUp(self):
        self.data = build_synthetic_jump()
        self.spr = SprFile(self.data)

    def test_header_and_counts(self):
        s = self.spr.summary()
        self.assertEqual(s["counts"]["rects"], 2)
        self.assertEqual(s["counts"]["sprites_60"], 2)
        self.assertEqual(s["counts"]["groups_8"], 2)
        self.assertEqual(s["counts"]["keyframes_36"], 2)
        self.assertEqual(s["counts"]["channels_112"], 1)
        self.assertEqual(s["counts"]["rec20"], 1)
        self.assertEqual(s["counts"]["anim_names"], 1)
        self.assertGreaterEqual(len(self.data), 0x110)

    def test_jump_name_and_no_idle(self):
        self.assertEqual(self.spr.anim_names(), ["Jump"])
        self.assertEqual(self.spr.find_anim("Jump"), 0)
        self.assertEqual(self.spr.find_anim("Idle"), -1)
        self.assertFalse(self.spr.summary()["has_idle"])

    def test_dummy_sentinel_and_negative_translation(self):
        rects = self.spr.rects()
        self.assertEqual(tuple(rects[0][k] for k in ("x", "y", "w", "h")), DUMMY_RECT)
        self.assertTrue(rects[0]["dummy_sentinel"])
        self.assertFalse(rects[1]["dummy_sentinel"])
        sprites = self.spr.sprites()
        self.assertTrue(sprites[0]["rect_is_dummy_sentinel"])
        self.assertFalse(sprites[1]["rect_is_dummy_sentinel"])
        self.assertEqual(sprites[1]["x"], -12.5)
        self.assertEqual(sprites[1]["y"], 3.0)
        self.assertEqual(sprites[1]["rotation_rad"], 0.0)

    def test_jump_clip_duration_and_chain(self):
        clip = self.spr.sanitize_clip("Jump")
        self.assertEqual(clip["ordinal"], 0)
        self.assertEqual(len(clip["parts"]), 1)
        ch = clip["parts"][0]["channel"]
        self.assertEqual(ch["duration"], 12.0)
        self.assertEqual(ch["next_channel"], 0)
        self.assertEqual(ch["chain_policy"], "loop")
        self.assertEqual(ch["rec20_start"], 0)
        self.assertEqual(ch["rec20_count"], 1)
        self.assertNotIn("kf1_start", ch)
        tr = clip["parts"][0]["tracks"][0]
        self.assertEqual(tr["count"], 2)
        self.assertTrue(tr["field_is_duration"])
        self.assertEqual(tr["duration_sum"], 12.0)
        self.assertEqual(tr["keys"][0]["duration"], 6.0)
        self.assertEqual(tr["keys"][0]["start_time"], 0.0)
        self.assertEqual(tr["keys"][1]["duration"], 6.0)
        self.assertEqual(tr["keys"][1]["start_time"], 6.0)
        visible = tr["keys"][1]["sprites"][0]
        self.assertEqual(visible["x"], -12.5)
        self.assertFalse(visible["rect_is_dummy_sentinel"])

    def test_missing_clip_raises(self):
        with self.assertRaises(SprError):
            self.spr.sanitize_clip("Idle")

    def test_samples_do_not_invent_easing(self):
        clip = self.spr.sanitize_clip("Jump")
        samples = sample_clip(clip, [0.0, 6.0, 9.0, 12.0])
        # t=0 is inside the first key (dummy, duration 6).
        s0 = samples[0]["parts"][0]
        self.assertEqual(s0["group_index"], 0)
        self.assertEqual(s0["playback"], "hold_step")
        self.assertFalse(s0["looped"])
        # t=6 and t=9 are inside the second key. interp 1 is stored but the
        # official tick does not ease; the visible sprite is used as-is.
        mid = samples[2]["parts"][0]
        self.assertEqual(mid["group_index"], 1)
        self.assertEqual(mid["interp_stored"], 1)
        self.assertEqual(mid["playback"], "hold_step")
        self.assertEqual(mid["key"]["sprites"][0]["x"], -12.5)
        # t=12 consumes both keys and loops back to the first.
        end = samples[3]["parts"][0]
        self.assertEqual(end["group_index"], 0)
        self.assertTrue(end["looped"])

    def test_oneshot_stops_after_duration(self):
        # Flip next_channel to -1 on a copy of the synthetic fixture by
        # rebuilding isn't needed: mutate via parser fields through play_at.
        clip = self.spr.sanitize_clip("Jump")
        ch = clip["parts"][0]["channels"][0]
        ch = dict(ch)
        ch["next_channel"] = -1
        ch["chain_policy"] = "one_shot"
        ev = play_at([ch], 0, 12.0)
        self.assertTrue(ev["stopped"])
        self.assertTrue(ev.get("ended"))
        self.assertFalse(ev["looped"])
        ev_in = play_at([ch], 0, 11.0)
        self.assertFalse(ev_in["stopped"])
        self.assertEqual(ev_in["group_index"], 1)

    def test_truncated_header(self):
        with self.assertRaises(SprError):
            SprFile(b"\0" * 32)


class PartMatrixTests(unittest.TestCase):
    def test_identity_and_layout(self):
        m = part_matrix(1.0, 1.0, 0.0, 0.0, 0.0)
        self.assertEqual(m, [1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0, 0, 0, 0])

    def test_scale_then_rotate_then_translate(self):
        import math
        m = part_matrix(2.0, 3.0, math.pi / 2, 10.0, -5.0)
        x, y = apply_matrix(m, 1.0, 0.0)   # scaled to (2,0), rotated to (0,2), translated
        self.assertAlmostEqual(x, 10.0, places=5)
        self.assertAlmostEqual(y, -3.0, places=5)
        x, y = apply_matrix(m, 0.0, 1.0)   # (0,3) -> (-3,0) -> (7,-5)
        self.assertAlmostEqual(x, 7.0, places=5)
        self.assertAlmostEqual(y, -5.0, places=5)


class UnicornSprTests(unittest.TestCase):
    def setUp(self):
        path = os.environ.get("GE_MAIN_IMG")
        if not path or not Path(path).is_file():
            self.skipTest("GE_MAIN_IMG is not set")
        from spr_harness import load_image, run_on_bytes
        self.image = load_image(Path(path))
        self.run_on_bytes = run_on_bytes

    def test_relocate_and_find_jump(self):
        spr = build_synthetic_jump()
        result = self.run_on_bytes(self.image, spr, "Jump", [0.0, 6.0, 12.0])
        self.assertTrue(result["native"]["relocate"]["relocated_flag"])
        self.assertTrue(result["native"]["relocate"]["pointers_match"])
        self.assertEqual(result["native"]["find_anim"], 0)
        self.assertTrue(result["native"]["accessor_pointers_ok"])
        self.assertTrue(result["native"].get("first_keyframe", {}).get("ok", True))


    def test_native_part_matrix_matches_host(self):
        from spr_harness import Harness
        h = Harness(self.image)
        cases = [
            (1.0, 1.0, 0.0, 0.0, 0.0),
            (1.0, 1.0, 0.15, 76.40, 42.26),
            (2.0, 0.5, -0.23, -69.50, 38.31),
            (1.0, 1.0, 0.0, 22.78, 180.31),
        ]
        for c in cases:
            native, flag = h.part_matrix(*c)
            host = part_matrix(*c)
            for a, b in zip(native, host):
                self.assertAlmostEqual(a, b, places=4, msg=str(c))
            # identity flag is set only for the exact identity
            self.assertEqual(flag, 1 if c == (1.0, 1.0, 0.0, 0.0, 0.0) else 0)


if __name__ == "__main__":
    unittest.main()
