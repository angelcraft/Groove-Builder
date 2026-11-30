"""Expected post-install bytes of the RAM-only probe module RX and of the hooked main words (GE-154 7281913524).

groove_probe_backup[39] (20 B each) lives in .text.trampolines_static, i.e. inside the module RX PT_LOAD, and
Hakkun fills it through the RW alias at install time, so the mapped RX is NOT the static ELF image once hkMain ran.
For trampoline site i < installed, i != 37, Hakkun (TrampolineStaticBase::installAtOffset, TRAMPOLINE_LEVEL 1):
  main+site      := B  module+groove_probe_entry_i          (one instruction when within +-128 MiB)
  backup_i[0]    := original word w0 (none of the 38 w0 words is PC-relative, so it is copied unchanged)
  backup_i[1]    := B  main+site+4                           (emitted at backup_i RX + 4)
  backup_i[2..4] := 0 (untouched constinit zeros)
Site 37 (perfect call site) := BL module+groove_probe_entry_37 in main; its backup slot stays zero.
Sites not installed keep a zero backup, except the site whose install FAILED (status 5/7/10, site `installed`, not
37): Hakkun builds the backup before RoModule::writeRo, so that one backup holds [w0, B site+4] while main is
unchanged there. Every other RX byte must equal the verified ELF.
This model is checked against the REAL Hakkun install code executed in Unicorn (tools/check_probe_reader.py).
A layout this model does not cover (far branch, PC-relative w0) is rejected, never skipped.
"""
import re
import struct
from pathlib import Path

PERFECT = 37
BACKUP = 20
MAX_B = 1 << 27  # +-128 MiB


def b_or_bl(src, dst, link=False):
    d = dst - src
    if d % 4 or not -MAX_B <= d < MAX_B:
        raise ValueError('branch out of single-instruction range: unsupported trampoline layout')
    return (0x94000000 if link else 0x14000000) | ((d >> 2) & 0x3FFFFFF)


def pc_relative(w):
    return ((w & 0x1F000000) == 0x10000000 or (w & 0x7C000000) == 0x14000000 or (w & 0xFF000010) == 0x54000000 or
            (w & 0x7E000000) == 0x34000000 or (w & 0x7E000000) == 0x36000000 or (w & 0x3B000000) == 0x18000000)


def site_words(sigs_path, order):
    """Original (w0, w1) of every hook site, from engine/src/sigs.hpp (the same gate hkMain checks)."""
    words = {}
    for m in re.finditer(r'\{"\w+", (0x[0-9A-Fa-f]+), (0x[0-9A-Fa-f]{8}), (0x[0-9A-Fa-f]{8}), true\}',
                         Path(sigs_path).read_text()):
        words.setdefault(int(m.group(1), 16), (int(m.group(2), 16), int(m.group(3), 16)))
    missing = [hex(o) for o in order if o not in words]
    if missing: raise ValueError('sigs.hpp lacks hook sites %s' % missing)
    return [words[o] for o in order]


FAILED_INSTALL = (5, 7, 10)


def expected(code, code_offset, backup_offset, entries, words, installed, main, base, status=0x100):
    """Return (expected RX bytes, {main address: expected u32}) for `installed` sites installed in order."""
    if not 0 <= installed <= len(entries): raise ValueError('installed out of range')
    rx = bytearray(code)
    lo = backup_offset - code_offset
    if lo < 0 or lo + BACKUP * len(entries) > len(code) or any(code[lo:lo + BACKUP * len(entries)]):
        raise ValueError('ELF backup pool not zero / not inside RX')
    hooked = {}
    def backup(i):
        site = main + words[i][2]
        w0 = words[i][0]
        if pc_relative(w0): raise ValueError('PC-relative original word at site %d: unsupported' % i)
        brx = base + backup_offset + BACKUP * i
        struct.pack_into('<II', rx, lo + BACKUP * i, w0, b_or_bl(brx + 4, site + 4))
    for i in range(installed):
        site = main + words[i][2]
        if i == PERFECT:
            hooked[site] = b_or_bl(site, base + entries[i], link=True)
            continue
        backup(i)
        hooked[site] = b_or_bl(site, base + entries[i])
        hooked[site + 4] = words[i][1]
    if status in FAILED_INSTALL and installed < len(entries) and installed != PERFECT:
        backup(installed)
    return bytes(rx), hooked


def from_elf(elf, sigs_path, order):
    """Static inputs of the model from the verified ELF."""
    syms = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols() if s.name}
    rx = [s for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD'][0]
    backup = syms['groove_probe_backup']
    lo, hi = syms['__static_trampolines_begin__']['st_value'], syms['__static_trampolines_end__']['st_value']
    start, end = backup['st_value'], backup['st_value'] + backup['st_size']
    # PT_LOAD placement: first PT_LOAD, flags exactly R+X, file-backed, and the array inside Hakkun's static pool
    if (backup['st_size'] != BACKUP * len(order) or rx['p_flags'] != 5 or rx['p_vaddr'] != 0
            or not (rx['p_vaddr'] <= lo <= start < end <= hi <= rx['p_vaddr'] + rx['p_filesz'])):
        raise ValueError('groove_probe_backup is not the expected RX array inside the static trampoline pool')
    entries = [syms['groove_probe_entry_%d' % i]['st_value'] for i in range(len(order))]
    words = [(w0, w1, off) for (w0, w1), off in zip(site_words(sigs_path, order), order)]
    return backup['st_value'], entries, words
