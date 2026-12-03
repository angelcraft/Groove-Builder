import unittest
from types import SimpleNamespace
from chart_clock_trace import ChartClockTrace, UC_ARM64_REG_LR, UC_ARM64_REG_SP, UC_ARM64_REG_X0

class CPU:
    def __init__(self):
        self.hooks = {}
        self.regs = {}
    def reg_read(self, register):
        return self.regs.get(register, 0)
    def hook_add(self, kind, callback, begin, end):
        self.hooks.setdefault(begin, []).append(callback)
    def at(self, address):
        for callback in list(self.hooks.get(address, [])):
            callback(self, address, 4, None)

class TraceTests(unittest.TestCase):
    def test_wait_entry_return_preserves_scheduled_and_relative_clocks(self):
        cpu = CPU()
        memory = {0x1278:960, 0x1010:-30, 0x1250:1}
        h = SimpleNamespace(mu=cpu, ri=lambda a: memory.get(a, 0))
        env = SimpleNamespace(h=h, S=SimpleNamespace(cur="child"),
                              m=SimpleNamespace(g=lambda name: hash(name)))
        trace = ChartClockTrace(env, 1, 0x100000)
        trace.origins[0x1000] = 480
        trace.frame = 7
        cpu.regs.update({UC_ARM64_REG_X0:0x1000, UC_ARM64_REG_X0+1:1440,
                         UC_ARM64_REG_LR:0x9000, UC_ARM64_REG_SP:0xa000})
        cpu.at(0x100000+0x514d70)
        memory[0x1278] = 2400
        cpu.at(0x9000)
        self.assertEqual([r["state"]["clock_278"] for r in trace.rows], [960,2400])
        self.assertEqual([r["relative_tick"] for r in trace.rows], [480,1920])
        self.assertEqual([r["frame"] for r in trace.rows], [7,7])
        self.assertEqual(trace.rows[0]["args"][1],1440)
        self.assertEqual(trace.rows[1]["event"],"wait-return")
        self.assertEqual(cpu.regs[UC_ARM64_REG_X0],0x1000)

    def test_overflow_is_explicit(self):
        cpu = CPU()
        env = SimpleNamespace(h=SimpleNamespace(mu=cpu,ri=lambda a:0),
                              m=SimpleNamespace(g=lambda name:hash(name)),
                              S=SimpleNamespace(cur="main"))
        trace = ChartClockTrace(env,1,0x100000)
        trace.LIMIT=1
        trace.record("cue",0)
        trace.record("cue",0)
        self.assertEqual(len(trace.output()["rows"]),1)
        self.assertEqual(trace.output()["dropped"],1)

if __name__ == "__main__":
    unittest.main()
