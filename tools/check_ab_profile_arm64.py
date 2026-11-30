"""Check the linked A/B emulation hook plan against the mandatory signature groups."""
import argparse
import json
from pathlib import Path
import re
import struct

from check_v0_arm64 import HEAP, Module


def verify(root):
    manifest = json.loads((root/'build-manifest.json').read_text())
    if not all(manifest.get(k) is True for k in ('ab_only', 'volatile_diagnostic', 'emulation')):
        raise ValueError('expected volatile A/B emulation profile')
    header = (Path(__file__).resolve().parents[1]/'engine/src/sigs.hpp').read_text()
    expected = set()
    for group in ('kSigsB2', 'kSigsV0', 'kSigsMulti'):
        body = header.split(' '+group+'[] = {', 1)[1].split('};', 1)[0]
        expected.update(int(offset,16) for offset in re.findall(
            r'\{"[^"]+", (0x\w+), 0x\w+, 0x\w+, true\}', body))
    m = Module(root/'build/GrooveHT3.nss')
    count = m.call('groove_hook_plan', HEAP, 64)
    assert 0 < count <= 64
    sites = [struct.unpack('<IIQQ', m.read(HEAP+24*i,24))[0] for i in range(count)]
    assert count == len(expected) and set(sites) == expected, (count, sorted(set(sites)^expected))
    print(f'{count} unique B2/Multi/V0 hook sites; no legacy or cosmetic entries')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('build', type=Path)
    verify(p.parse_args().build)
