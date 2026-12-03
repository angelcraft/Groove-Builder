"""Private T10 scenarios for C, using the existing cooperative scheduler."""

def run_chart(env, stage, expected, checkpoint=None):
    """Advance the shared Runner to finish or to an observed chart event."""
    if checkpoint is None:
        assert env.run_to_finish(stage, "5gMRunE", maxk=256) is not None
        return
    for _ in range(256):
        if len(env.chart) >= len(expected):
            break
        env.tick(stage, 1)
    assert env.chart == expected, (checkpoint, env.chart)


def observe_chart(env, hook_code, x1):
    """Capture chronological events at the game boundary and chart-local clocks."""
    h, m = env.h, env.m
    origins = {}
    env.chart = []

    def start(cpu, address, size, data):
        thread = cpu.reg_read(x1)
        origins[thread] = h.ri(thread + 0x278)

    for name in ("13mSwitchThreadEPvS0_", "10mCueThreadILi0EEEvPvS1_", "10mCueThreadILi1EEEvPvS1_"):
        address = m.g(name)
        h.mu.hook_add(hook_code, start, begin=address, end=address)

    def wrap(off, previous):
        def event(hh, args):
            thread = args[1]
            if thread in origins:
                tick = hh.ri(thread + 0x278) - origins[thread]
                assert tick % 480 == 0
                if off == 0x4D7B40:
                    slot, arg = args[2], 0
                else:
                    slot = next(k for k, ptr in hh.scenes.items() if ptr == args[0])
                    arg = (args[2] & 0x7fffffff) - (args[2] & 0x80000000)
                    assert all((v & 0xffffffff) == 0 for v in args[3:6])
                env.chart.append((tick // 480, off, slot, arg))
            return previous(hh, args) if previous else None
        return event

    for off in (0x4D7B40, 0x217960, 0x1B8DB0):
        h.pre[off] = wrap(off, h.pre.get(off))
    return origins
