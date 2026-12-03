import unittest
from runner_time import RunnerTime

class MusicalWaits(unittest.TestCase):
    def test_different_waits_share_time_in_actual_execution_order(self):
        time = RunnerTime()
        # deadlines already published by workers blocked inside native wait
        deadlines = {"cut":1920, "ring":960, "frog":1920}
        plans = {"cut":iter([3840,5760,7680]),
                 "ring":iter([2400,3840,5280]),
                 "frog":iter([3840,5760,7680])}
        done, emitted = set(), []
        def step(t):
            emitted.append((t, time.now))
            try:deadlines[t] = next(plans[t])
            except StopIteration:done.add(t)
        while time.advance(lambda:list(deadlines), lambda t:3 if t in done else 1,
                           deadlines.get, step):
            pass
        self.assertEqual([tick for _,tick in emitted],
                         [960,1920,1920,2400,3840,3840,3840,5280,5760,5760,7680,7680])
        self.assertLess(emitted.index(("ring",5280)),emitted.index(("cut",7680)))

    def test_newborn_equal_deadline_and_retry_domain(self):
        time=RunnerTime()
        deadlines={1:0}
        states={1:0}
        seen=[]
        def step(t):
            seen.append((t,time.now))
            states[t]=3
            if t==1:deadlines[2]=0;states[2]=0
        for _ in range(2):
            time.advance(lambda:list(deadlines),states.get,deadlines.get,step)
        self.assertEqual(seen,[(1,0),(2,0)])

    def test_late_deadline_fails_without_rewriting_clock(self):
        time=RunnerTime();time.now=10
        with self.assertRaises(AssertionError):
            time.advance(lambda:[1],lambda t:1,lambda t:9,lambda t:self.fail())

if __name__=="__main__":
    unittest.main()
