#!/usr/bin/env python3
"""Synthetic SPR tests that need no game assets.

    python3 tests/emulation/test_spr_harness.py
    GE_MAIN_IMG=/private/main.img python3 tests/emulation/test_spr_harness.py
"""
from __future__ import annotations

import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from spr_parse import (  # noqa: E402
    DUMMY_RECT, SprError, SprFile, apply_matrix, build_synthetic_jump, compose_world,
    compose_world_slots, identity_matrix, local_corners, mul_matrix, part_matrix,
    play_at, sample_clip, world_quad,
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

    def test_native_mul_and_world_quads_match_host(self):
        from spr_harness import Harness
        h = Harness(self.image)
        a = part_matrix(1, 1, 0, 10, 0)
        b = part_matrix(1, 1, math.pi / 2, 0, 0)
        native = h.mul_matrix(a, b)
        host = mul_matrix(a, b)
        for x, y in zip(native, host):
            self.assertAlmostEqual(x, y, places=5)
        nx, ny = apply_matrix(native, 0, 0)
        self.assertAlmostEqual(nx, 0.0, places=5)
        self.assertAlmostEqual(ny, 10.0, places=5)
        cases = [
            (1.0, 1.0, 0.15229836106300354, 76.39697265625, 42.263458251953125, 113.0, 80.0),
            (1.0, 1.0, 0.06846420466899872, -2.05466365814209, 190.9981231689453, 278.0, 298.0),
            (2.770700693130493, 0.3609195351600647, 0.0, 0.0, 0.0, 117.0, 117.0),
        ]
        for sx, sy, rot, tx, ty, width, height in cases:
            local, _ = h.part_matrix(sx, sy, rot, tx, ty)
            for u, v in zip(local, part_matrix(sx, sy, rot, tx, ty)):
                self.assertAlmostEqual(u, v, places=4)
            world = compose_world(identity_matrix(), local)
            for u, v in zip(world, local):
                self.assertAlmostEqual(u, v, places=5)
            q = world_quad(sx, sy, rot, tx, ty, width, height)
            for (lx, ly), corner in zip(local_corners(width, height), q["corners"]):
                px, py = h.xform_point(world, lx, ly)
                self.assertAlmostEqual(px, corner["x"], places=4)
                self.assertAlmostEqual(py, corner["y"], places=4)

    def test_native_slot_order_matches_host(self):
        from spr_harness import Harness
        h = Harness(self.image)
        root = part_matrix(1, 1, 0, 10, 0)
        rot = part_matrix(1, 1, math.pi / 2, 0, 0)
        # Official slot0: W := slot0 · root  == mul_matrix(root, slot0)
        n0 = h.mul_matrix(root, rot)
        h0 = compose_world_slots(root, identity_matrix(), slot0=rot)
        for a, b in zip(n0, h0):
            self.assertAlmostEqual(a, b, places=5)
        # Official slot1: W := root · slot1 == mul_matrix(slot1, root)
        n1 = h.mul_matrix(rot, root)
        h1 = compose_world_slots(root, identity_matrix(), slot1=rot)
        for a, b in zip(n1, h1):
            self.assertAlmostEqual(a, b, places=5)
        px0, py0 = h.xform_point(n0, 0, 0)
        px1, py1 = h.xform_point(n1, 0, 0)
        self.assertAlmostEqual(px0, 0.0, places=5)
        self.assertAlmostEqual(py0, 10.0, places=5)
        self.assertAlmostEqual(px1, 10.0, places=5)
        self.assertAlmostEqual(py1, 0.0, places=5)

    def test_native_draw_submit_records_atlas_rect(self):
        from spr_harness import Harness
        h = Harness(self.image)
        h.install_renderer_stubs()
        spr_ptr = h.load_spr(build_synthetic_jump())
        holder = h.holder(spr_ptr)
        texid = 7
        h.mu.mem_write(holder + 0x10, __import__("struct").pack("<I", texid))
        m0, m1, m2 = h.alloc(0x40, 0), h.alloc(0x40, 0), h.alloc(0x40, 0)
        side = h.alloc(0x10, 0)
        # Dummy sentinel (rect 0, x+w < 0) must not call vfunc 0xA8.
        skipped = h.draw_submit(holder, 0, m0, m1, m2, tex_side=side)
        self.assertFalse(any(c["vfunc"] == 0xA8 for c in skipped))
        recs = h.draw_submit(holder, 1, m0, m1, m2, tex_side=side, w5=1, w6=2, w7=3)
        vf = {c["vfunc"]: c for c in recs}
        self.assertEqual(set(vf), {0x90, 0x98, 0xA0, 0xA8})
        self.assertEqual(vf[0x90]["x1"], m0)
        self.assertEqual(vf[0x98]["x1"], m1)
        self.assertEqual(vf[0xA0]["x1"], m2)
        a8 = vf[0xA8]
        self.assertEqual(a8["x1"], texid)
        self.assertEqual(a8["x2"], 1)
        self.assertEqual(a8["x3"], 2)
        self.assertEqual(a8["x4"], 3)
        self.assertEqual(a8["x5"], side)
        self.assertAlmostEqual(a8["s0"], 10.0, places=5)
        self.assertAlmostEqual(a8["s1"], 10.0, places=5)
        self.assertAlmostEqual(a8["s2"], 20.0, places=5)
        self.assertAlmostEqual(a8["s3"], 20.0, places=5)


class JumpComposeTests(unittest.TestCase):
    def test_body_and_limbs_coexist_in_group_55_model(self):
        # Sanitized TRS from official Jump group 55 (channel 83). Body is present.
        layers = [
            ("limb_a", 47, 113, 80, 0.15229836106300354, 76.39697265625, 42.263458251953125),
            ("mid", 38, 186, 111, 0.06846420466899872, 22.776580810546875, 180.3063507080078),
            ("body", 37, 278, 298, 0.06846420466899872, -2.05466365814209, 190.9981231689453),
            ("limb_b", 46, 74, 84, -0.22733736038208008, -69.49746704101562, 38.31370544433594),
        ]
        self.assertEqual([n for n, *_ in layers], ["limb_a", "mid", "body", "limb_b"])
        _, _, w, h, rot, tx, ty = layers[2]
        # Unrotated, the body edge sits at ty-h/2 ~ 42, meeting the limb centres.
        self.assertAlmostEqual(ty - h / 2, 42.0, places=0)
        q = world_quad(1.0, 1.0, rot, tx, ty, w, h)
        ys = [c["y"] for c in q["corners"]]
        self.assertLess(min(ys), 42.0)
        self.assertGreater(max(ys), 300.0)

    def test_identity_parents_leave_local_unchanged(self):
        m = part_matrix(1, 1, 0.3, 10, 20)
        self.assertEqual(compose_world(identity_matrix(), identity_matrix(), m), m)

    def test_slot_operand_order_differs(self):
        # Translations commute; rotation does not. Official slot0 is left-multiply
        # (applied after the root); slot1 is right-multiply (applied first).
        root = part_matrix(1, 1, 0, 10, 0)
        rot = part_matrix(1, 1, math.pi / 2, 0, 0)
        local = identity_matrix()
        w0 = compose_world_slots(root, local, slot0=rot)
        w1 = compose_world_slots(root, local, slot1=rot)
        x0, y0 = apply_matrix(w0, 0, 0)
        x1, y1 = apply_matrix(w1, 0, 0)
        self.assertAlmostEqual(x0, 0.0, places=5)
        self.assertAlmostEqual(y0, 10.0, places=5)
        self.assertAlmostEqual(x1, 10.0, places=5)
        self.assertAlmostEqual(y1, 0.0, places=5)
        # A naive left-fold compose_world(root, rot) matches slot0, not slot1.
        left = compose_world(root, rot)
        for a, b in zip(left, w0):
            self.assertAlmostEqual(a, b, places=5)
        self.assertNotEqual([round(v, 5) for v in w0], [round(v, 5) for v in w1])

    def test_group_55_official_submit_is_last_to_first(self):
        # File / catalog order is 47, 38, 37, 46. 0x5001C0 walks count-1..0
        # and 0x4FE5F0 submits after each sprite's children, so later submits
        # are the earlier list entries (painter front if later = on top).
        file_order = [47, 38, 37, 46]
        official_submit = list(reversed(file_order))
        self.assertEqual(official_submit, [46, 37, 38, 47])



class HoopCatalogTests(unittest.TestCase):
    def test_hoop_sanitized_catalog_structure(self):
        path = ROOT / "reports/GE-SPR/HOOP_SANITIZED.json"
        self.assertTrue(path.is_file())
        import json
        doc = json.loads(path.read_text())
        self.assertEqual(doc["build"], "03FF4A3B")
        self.assertEqual(doc["game"], "Hoop Trundling (RING)")
        main = doc["files"][0]
        self.assertEqual(len(main["anim_names"]), 28)
        self.assertIn("Jump", main["anim_names"])
        self.assertIn("55", main["groups"])
        layers = main["groups"]["55"]["layers"]
        self.assertEqual([L["rect_index"] for L in layers], [47, 38, 37, 46])
        self.assertEqual(layers[2]["w"], 278)
        self.assertEqual(layers[2]["h"], 298)
        # keys of the visible Jump start reference group 55 first
        jump = next(c for c in main["clips"] if c["name"] == "Jump")
        visible = next(s for s in jump["starts"] if s.get("start_channel") == 83)
        self.assertEqual(visible["chain"], [83, 81, 82])
        self.assertEqual(visible["keys"][0]["group_index"], 55)
        parents = doc["runtime_parents"]
        self.assertEqual(parents["mgr+0x2878"]["status"], "proven")
        self.assertIn("not proven", parents["obj+0x128_0x130_0x138"]["status"])
        self.assertIn("proven", parents["obj+0xA8"]["status"])


if __name__ == "__main__":
    unittest.main()
