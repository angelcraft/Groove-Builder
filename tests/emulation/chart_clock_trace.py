"""Passive private T10 trace. Frame is a harness ordinal, not a game tick."""
from unicorn.arm64_const import (
    UC_ARM64_REG_LR, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X1,
)

class ChartClockTrace:
    LIMIT = 16000

    def __init__(self, env, hook_code, game_base):
        self.env = env
        self.rows = []
        self.dropped = 0
        self.origins = {}
        self.workers = {}
        self.parents = {}
        self.pending = {}
        self.hooked_returns = set()
        self.frame = 0
        self.step = None
        self.attempt = 0
        h = env.h
        sites = {
            0x514A90: ("constructor", 0), 0x5153A0: ("append", 1),
            0x514E00: ("step", 0), 0x514D70: ("wait", 0),
            0x514FF0: ("restore", 0), 0x514FB0: ("push", 0),
            0x514FD0: ("pop", 0), 0x217960: ("hoop", 1),
            0x1B8DB0: ("frog3", 1), 0x4D7B40: ("cut", 1),
        }

        def returning(cpu, pc, size, data):
            key = (env.S.cur, cpu.reg_read(UC_ARM64_REG_SP), pc)
            pending = self.pending.get(key)
            if pending:
                event, thread = pending.pop()
                self.record(event + "-return", thread)

        def entering(name, argument):
            def callback(cpu, pc, size, data):
                args = [cpu.reg_read(UC_ARM64_REG_X0+i) for i in range(6)]
                thread = args[argument]
                if name == "constructor":
                    self.parents[thread] = args[5]
                self.record(name, thread, args=args)
                if name not in ("hoop", "frog3", "cut"):
                    lr = cpu.reg_read(UC_ARM64_REG_LR)
                    key = (env.S.cur, cpu.reg_read(UC_ARM64_REG_SP), lr)
                    self.pending.setdefault(key, []).append((name, thread))
                    if lr not in self.hooked_returns:
                        self.hooked_returns.add(lr)
                        h.mu.hook_add(hook_code, returning, begin=lr, end=lr)
            return callback

        for offset, (name, argument) in sites.items():
            address = game_base + offset
            h.mu.hook_add(hook_code, entering(name, argument), begin=address, end=address)
        for name in ("13mSwitchThreadEPvS0_", "10mCueThreadILi0EEEvPvS1_",
                     "10mCueThreadILi1EEEvPvS1_", "15mDirectorThreadEPvS0_"):
            address = env.m.g(name)
            def worker(cpu, pc, size, data, name=name):
                thread = cpu.reg_read(UC_ARM64_REG_X1)
                self.origins[thread] = h.ri(thread+0x278)
                self.workers[thread] = name
                self.record("worker-start", thread)
            h.mu.hook_add(hook_code, worker, begin=address, end=address)

    def state(self, thread):
        if not thread:
            return None
        h = self.env.h
        return dict(clock_278=h.ri(thread+0x278), debt_10=h.ri(thread+0x10),
                    state_250=h.ri(thread+0x250))

    def record(self, event, thread, args=None):
        if len(self.rows) >= self.LIMIT:
            self.dropped += 1
            return
        current = self.state(thread)
        origin = self.origins.get(thread)
        self.rows.append(dict(
            sequence=len(self.rows), attempt=self.attempt, frame=self.frame,
            runner_time=getattr(getattr(self.env, "runner_time", None), "now", None),
            step_thread=self.step, os_thread=self.env.S.cur, event=event,
            thread=thread, worker=self.workers.get(thread),
            parent=self.parents.get(thread), parent_state=self.state(self.parents.get(thread)),
            origin=origin, relative_tick=None if origin is None else current["clock_278"]-origin,
            state=current, args=args,
        ))

    def output(self):
        return dict(rows=self.rows, dropped=self.dropped,
                    frame_unit="one Env.tick sweep; no assumed conversion to native ticks",
                    common_runner_clock="harness scheduled deadline domain; native Runner clock field unidentified")
