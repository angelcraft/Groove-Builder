"""Event-driven harness clock for SeqThread scheduled deadlines.

SeqThread +0x278 is advanced by wait before the worker blocks. STEP resumes
that blocked worker. Advancing STEP once per list element ignores the deadline.
This adapter chooses the next scheduled time and calls native STEP only there.
It never writes the thread clock, debt, state or event flags.
"""

class RunnerTime:
    def __init__(self):
        self.now = 0

    def advance(self, threads, state, deadline, step):
        runnable = [t for t in threads() if state(t) in (0, 1)]
        if not runnable:
            return False
        scheduled = {t: deadline(t) for t in runnable}
        due = min(scheduled.values())
        if due < self.now:
            raise AssertionError(("Runner deadline moved behind shared time", due, self.now))
        self.now = due
        # Preserve native linked-list order for equal deadlines. A child
        # appended during STEP is considered on the next advance at its deadline.
        for thread in runnable:
            if scheduled[thread] == due and state(thread) in (0, 1):
                step(thread)
        return True
