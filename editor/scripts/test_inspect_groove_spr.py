"""Synthetic SPR tests. No game resources are required."""

import runpy
import struct
import unittest
from pathlib import Path

inspect = runpy.run_path(str(Path(__file__).with_name("inspect-groove-spr.py")))["inspect"]


def fixture(*, compact, channel_span=1, name_offset=0):
    header_size = 0x110 if compact else 0x118
    data = bytearray(header_size)
    struct.pack_into("<14I", data, 0, 0, 1, 1, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0)
    for index in range(14):
        start = len(data)
        if index == 0:
            data.extend(struct.pack("<4i", -1, 0, 4, 4))
        if index == 3:
            data.extend(struct.pack("<28i", 0, channel_span, *([0] * 26)))
        if index == 11:
            data.extend(b"Test\0")
        end = len(data)
        struct.pack_into("<Q", data, 56 + index * 16, start)
        if index != 13 or not compact:
            struct.pack_into("<Q", data, 64 + index * 16, end)
        if index == 0:
            data.extend(bytes(60))
        if index == 2:
            data.extend(bytes(12))
        if index == 10:
            data.extend(struct.pack("<H", name_offset))
    return data


class SprInspectorTests(unittest.TestCase):
    def test_both_directory_layouts_preserve_negative_sprite_reference(self):
        for compact in (False, True):
            report = inspect(fixture(compact=compact), all_records=True)
            self.assertEqual(report["name_channel_candidates"][0]["sprite_indices"], [0])
            self.assertEqual(report["sprite_references"]["referenced_negative_x_count"], 1)

    def test_rejects_bad_span_and_name_offset(self):
        report = inspect(fixture(compact=True, channel_span=2), all_records=True)
        self.assertEqual(report["name_channel_candidates"], [])
        self.assertIn("span", report["name_channel_diagnostic"])
        report = inspect(fixture(compact=False, name_offset=1), all_records=True)
        self.assertNotIn("11", report["name_indexes"])
        self.assertEqual(report["name_channel_candidates"], [])

    def test_truncated_directory(self):
        with self.assertRaises(ValueError):
            inspect(bytes(0x10F))


if __name__ == "__main__":
    unittest.main()
