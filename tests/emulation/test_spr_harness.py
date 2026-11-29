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

from spr_parse import DUMMY_RECT, SprError, SprFile, build_synthetic_jump, sample_clip  # noqa: E402


class SyntheticSprTests(unittest.TestCase):
    def setUp(self):
        self.data = build_synthetic_jump()
        self.spr = SprFile(self.data)

    def test_header_and_counts(self):
        s = self.spr.summary()
        self.assertEqual(s["counts"]["rects"], 2)
        self.assertEqual(s["counts"]["sprites_60"], 2)
        self.assertEqual(s["counts"]["groups_8"], 2)
        self.assertEqual(s["counts"]["keyframes_36"], 3)
        self.assertEqual(s["counts"]["channels_112"], 1)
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
        tr = clip["parts"][0]["tracks"][0]
        self.assertEqual(tr["count"], 3)
        self.assertEqual(tr["keys"][0]["time"], 0.0)
        self.assertEqual(tr["keys"][1]["time"], 6.0)
        self.assertEqual(tr["keys"][2]["time"], 12.0)
        self.assertTrue(tr["times_monotonic"])
        visible = tr["keys"][1]["sprites"][0]
        self.assertEqual(visible["x"], -12.5)
        self.assertFalse(visible["rect_is_dummy_sentinel"])

    def test_missing_clip_raises(self):
        with self.assertRaises(SprError):
            self.spr.sanitize_clip("Idle")

    def test_samples_do_not_invent_easing(self):
        clip = self.spr.sanitize_clip("Jump")
        samples = sample_clip(clip, [0.0, 6.0, 9.0, 12.0])
        self.assertEqual(samples[0]["parts"][0]["tracks"][0]["key"]["time"], 0.0)
        # t=9 sits between 6 (interp 1, unverified) and 12; the last key
        # with time <= t is used and the unverified interp is labelled.
        mid = samples[2]["parts"][0]["tracks"][0]
        self.assertEqual(mid["key"]["time"], 6.0)
        self.assertEqual(mid["interp_unverified"], 1)

    def test_truncated_header(self):
        with self.assertRaises(SprError):
            SprFile(b"\0" * 32)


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


if __name__ == "__main__":
    unittest.main()
