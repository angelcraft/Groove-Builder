import struct
import unittest
import hashlib
import tempfile
from pathlib import Path
from unittest.mock import patch
import native_music_report
from native_music_report import function_graph

class GraphBoundaries(unittest.TestCase):
    def test_return_does_not_swallow_next_function(self):
        # ret; bl #16; ret. A padding-only scan used to include the next body.
        raw=struct.pack('<5I',0xd65f03c0,0x94000003,0xd65f03c0,0,0xd65f03c0)
        node=function_graph(raw,0)
        self.assertEqual(len(node['instructions']),1)
        self.assertEqual(node['direct_targets'],[])

    def test_conditional_return_and_separate_tail(self):
        # cbz x0,#8; ret; b #16; unreachable call; ret
        raw=struct.pack('<5I',0xb4000040,0xd65f03c0,0x14000002,0x94000001,0xd65f03c0)
        node=function_graph(raw,0)
        self.assertEqual([x['site'] for x in node['instructions']],['0x0','0x4','0x8'])
        self.assertEqual(node['tail_targets'],[16])
        self.assertEqual(node['direct_targets'],[])

    def test_bindings_reads_actual_slots_and_format(self):
        raw=bytearray(0x1400000)
        struct.pack_into('<Q',raw,0xD560A0,0x100)
        struct.pack_into('<I',raw,0x100,0xd65f03c0)
        raw[0xA803F0:0xA803F9]=b"%s/%s.cw\0"
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'synthetic.img';p.write_bytes(raw)
            with patch.object(native_music_report,'PIN',hashlib.sha256(raw).hexdigest()):
                result=native_music_report.analyze_bindings(p)
            self.assertEqual(result['factory_vtable_slots'][0]['raw_image_value'],'0x100')
            self.assertFalse(result['factory_vtable_slots'][1]['code_offset'])
            self.assertEqual(result['resource_path_format'],'%s/%s.cw')
            self.assertFalse(result['live_pointer_or_abi_verified'])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'wrong.img';p.write_bytes(b'wrong')
            with self.assertRaises(ValueError):native_music_report.analyze_bindings(p)

if __name__=='__main__':
    unittest.main()
