"""A runnable child must not monopolize all instruction-budget slices."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from sched import Sched, G, STK, RET
from harness import UC_ARM64_REG_PC, UC_ARM64_REG_X0

class CPU:
    def reg_read(self, reg):
        return 0
    def reg_write(self, reg, value):
        pass

class Fairness(unittest.TestCase):
    def test_preempted_child_rotates(self):
        h = SimpleNamespace(mu=CPU(), pre={}, phase="tick")
        scheduler = Sched(h)
        for key in (1, 2):
            scheduler.th[key] = dict(name=f"T{key}",entry=G+key,arg=0,sp=STK,
                                     state="runnable",ctx=None,wait=None)
        runs = []
        def execute(pc, ctx=None, regs=None):
            if scheduler.cur == "main":
                if not runs:
                    return (("join", 1), "main")
                return None
            runs.append(scheduler.cur)
            if scheduler.cur == "T1" and runs.count("T1") == 1:
                return ("budget", "child")
            return None
        with patch.object(scheduler, "_run", side_effect=execute):
            scheduler.call(G)
        self.assertEqual(runs, ["T1", "T2", "T1"])

if __name__ == "__main__":
    unittest.main()
