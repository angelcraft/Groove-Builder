"""Check per-thread attribution with two short AArch64 leaf functions."""
import struct
import unittest
from types import SimpleNamespace
from sched import Sched, G, RET, STK, UC_ARM64_REG_SP, UC_ARM64_REG_LR
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM


class StackSampling(unittest.TestCase):
    def test_separate_stacks_and_resumed_slice(self):
        mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        mu.mem_map(G, 4096)
        # sub sp,sp,#32; add sp,sp,#32; ret
        mu.mem_write(G, struct.pack('<3I', 0xd10083ff, 0x910083ff, 0xd65f03c0))
        mu.mem_write(G+16, struct.pack('<3I', 0xd10103ff, 0x910103ff, 0xd65f03c0))
        peaks = {}
        sched = Sched(SimpleNamespace(mu=mu, pre={}), peaks)
        why, ctx = sched._run(G, regs={UC_ARM64_REG_SP:STK, UC_ARM64_REG_LR:RET}, count=1)
        self.assertEqual(why, 'budget')
        sched.cur = 'worker'
        self.assertIsNone(sched._run(G+16, regs={UC_ARM64_REG_SP:STK+4096, UC_ARM64_REG_LR:RET}))
        sched.cur = 'main'
        self.assertIsNone(sched._run(0, ctx=ctx))
        self.assertEqual(peaks, {'main':32, 'worker':64})


if __name__ == '__main__':
    unittest.main()
