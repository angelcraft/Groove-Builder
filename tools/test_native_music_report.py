import struct
import unittest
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

if __name__=='__main__':
    unittest.main()
