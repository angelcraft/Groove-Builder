// GE-154 phase 2 (Grok): INERT, RAM-ONLY stack probe profile. Installs exactly the 39 A/B sites in the A/B order with
// the same signature gates and fail-closed group boundaries; every hook only samples the stack pointer against the
// current thread's nn::os::ThreadType stack bounds and then continues in the original code (trampoline backup /
// original BL callee). No file system, no SDK call, no svc, no stack use, no game memory written, no A/B adoption.
// All results live in one fixed RAM block (groove_probe, 2736 bytes, module .data) that the PC reads over
// sys-botbase (tools/read_probe_result.py). A sample is a measurement, not a bound.
#include <cstdint>
#include <cstring>
#include <hk/hook/Trampoline.h>
#include <hk/ro/RoUtil.h>
#include "sigs.hpp"

namespace {
constexpr int kSites = 39, kPerfect = 37;
// Exactly the A/B install order (installB2, installMulti, installV0 of main.cpp under GROOVE_AB_ONLY).
#define GROOVE_PROBE_ORDER \
    0x2AB5F0, 0x2ABA50, 0x2ABEB0, 0x2AC310, 0x2AC750, 0x4291A0, 0x4291D0, 0x429200, 0x429230, 0x429260, \
    0x420C40, 0x420C70, 0x420CA0, 0x420CD0, 0x420D00, 0x509640, 0x5096F0,               /* B2, H-B2 last */ \
    0x4207F0, 0x420720, 0x4202C0,                                                       /* R21, ctor last */ \
    0x1CE200, 0x1D2CC0, 0x1CBCA0, 0x1CD4E0, 0x1CC420, 0x3F70, 0x1D3130, 0x48B0, 0x4A30, 0x4A70, \
    0x4890, 0x4860, 0x137050, 0x1D39D0, 0x1D38A0, 0x3D60, 0x2064A0, 0x206A54, 0x1CD9A0  /* V0, MapInit last */
constexpr uint32_t kOrder[kSites] = {GROOVE_PROBE_ORDER};
constexpr int kB2End = 17, kMultiEnd = 20;
constexpr uintptr_t oPerfectTarget = 0x2CC0;
constexpr uint64_t kNone = ~0ull;
}

// One record per site, written only by probe_entries.S with exclusive load/store. Per thread-stack class: number of
// valid samples and the minimum free bytes below the entry SP (SP - ThreadType stack base). invalid = no ThreadType
// or SP outside [base, base+size). Update order per sample: class minFree, class count, then count, so a quiescent
// snapshot satisfies count == invalid + n64k + n1m + nOther and nX > 0 => minFreeX != ~0.
struct ProbeSite {
    uint64_t count, invalid, n64k, minFree64k, n1m, minFree1m, nOther, minFreeOther;
};
struct ProbeBlock {
    char magic[8];              // "GRVPRB02"
    uint32_t version;           // 2
    uint32_t blockBytes;        // 2736
    uint32_t sites;             // 39
    uint32_t installed;         // sites installed by hkMain, in order
    uint32_t status;            // 0 hkMain not run, 0x11 running, failure 1..10, 0x100 all 39 installed
    uint32_t recordBytes;       // 64
    uint32_t offsetsAt;         // 64
    uint32_t recordsAt;         // 224
    uint32_t tailAt;            // 2720
    uint32_t reserved[5];
    uint32_t offsets[40];       // kOrder, then 0
    ProbeSite site[kSites];
    char tail[16];              // "GRVPRB02-END" + 4 NUL
};
static_assert(sizeof(ProbeSite) == 64 && sizeof(ProbeBlock) == 2736);
static_assert(__builtin_offsetof(ProbeBlock, offsets) == 64 && __builtin_offsetof(ProbeBlock, site) == 224 &&
              __builtin_offsetof(ProbeBlock, tail) == 2720, "probe_entries.S and the PC reader assume this layout");
static_assert(sizeof(hk::hook::detail::TrampolineBackup) == 20, "probe_entries.S assumes 20-byte backups");

#define S(i) {0, 0, 0, kNone, 0, kNone, 0, kNone}
#define S10 S(0), S(1), S(2), S(3), S(4), S(5), S(6), S(7), S(8), S(9)
extern "C" {
// Statically initialised (.data): the marker, layout and order are in RAM even if hkMain never runs.
__attribute__((used, retain, visibility("default"), aligned(64))) constinit ProbeBlock groove_probe = {
    {'G', 'R', 'V', 'P', 'R', 'B', '0', '2'}, 2, sizeof(ProbeBlock), kSites, 0, 0, 64, 64, 224, 2720, {},
    {GROOVE_PROBE_ORDER, 0}, {S10, S10, S10, S(0), S(1), S(2), S(3), S(4), S(5), S(6), S(7), S(8)},
    {'G', 'R', 'V', 'P', 'R', 'B', '0', '2', '-', 'E', 'N', 'D'}};
__attribute__((used, retain, visibility("default"))) uintptr_t groove_probe_perfect_target;
// Static trampoline backups (Hakkun pool section, mapped RW by the loader). Index = install order; 37 is unused.
__attribute__((used, retain, aligned(16))) section(.text.trampolines_static)
constinit hk::hook::detail::TrampolineBackup groove_probe_backup[kSites];
#define X(i) void groove_probe_entry_##i();
X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11) X(12) X(13) X(14) X(15) X(16) X(17) X(18) X(19)
X(20) X(21) X(22) X(23) X(24) X(25) X(26) X(27) X(28) X(29) X(30) X(31) X(32) X(33) X(34) X(35) X(36) X(37) X(38)
#undef X
}
#undef S
#undef S10
static void (*const kEntries[kSites])() = {
#define X(i) groove_probe_entry_##i,
X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11) X(12) X(13) X(14) X(15) X(16) X(17) X(18) X(19)
X(20) X(21) X(22) X(23) X(24) X(25) X(26) X(27) X(28) X(29) X(30) X(31) X(32) X(33) X(34) X(35) X(36) X(37) X(38)
#undef X
};

// Out of line so the install is a single call (as HookOneInstr is in the A/B build) and the static plan check can
// intercept it: (this, module, offset, instr).
struct ProbeOneInstr : hk::hook::HookOneInstr {
    __attribute__((noinline, used, visibility("default"))) hk::Result installAtOffset(const hk::ro::RoModule* m, ptr off, hk::hook::Instr instr) {
        return HookOneInstr::installAtOffset(m, off, instr);
    }
};
namespace {
struct ProbeTrampoline : hk::hook::TrampolineStaticBase {
    hk::Result install(const hk::ro::RoModule* m, uint32_t off, int i) {
        return installAtOffset(m, off, reinterpret_cast<ptr>(kEntries[i]), groove_probe_backup[i].getRw());
    }
};
ProbeTrampoline gTramp[kSites];
ProbeOneInstr gPerfectSite;
uintptr_t gBase = 0;

bool looksHooked(uint32_t w) { return (w & 0xFC000000) == 0x14000000 || (w & 0xFF000000) == 0x58000000; }
bool checkSigList(const Sig* list, int n) {  // same rule as main.cpp checkSigList
    for (int i = 0; i < n; i++) {
        const uint32_t* p = reinterpret_cast<const uint32_t*>(gBase + list[i].off);
        if (p[0] == list[i].w0 && p[1] == list[i].w1) continue;
        if (!list[i].hookSite && looksHooked(p[0])) continue;
        return false;
    }
    return true;
}
template <size_t N> bool sigs(const Sig (&l)[N]) { return checkSigList(l, int(N)); }
bool installRange(const hk::ro::RoModule* main, int from, int to) {
    for (int i = from; i < to; i++) {
        bool ok;
        if (i == kPerfect) {
            uintptr_t site = gBase + kOrder[i], entry = reinterpret_cast<uintptr_t>(kEntries[i]);
            ok = gPerfectSite.installAtOffset(main, kOrder[i], hk::hook::makeBL(site, entry)).succeeded();
        } else {
            ok = gTramp[i].install(main, kOrder[i], i).succeeded();
        }
        if (!ok) return false;
        groove_probe.installed = i + 1;
    }
    return true;
}
}

// status: 1 no main, 2 build id, 3 kSigs, 4 B2 sigs, 5 B2 install, 6 Multi sigs, 7 Multi install, 8 V0 sigs,
//         9 perfect BL range/target, 10 V0 install, 0x100 all 39 installed (inert).
extern "C" void hkMain() {
    auto& h = groove_probe;
    h.status = 0x11;
    const auto* main = hk::ro::getMainModule();
    if (!main) { h.status = 1; return; }
    constexpr uint8_t id[] = {3, 255, 74, 59, 236, 150, 189, 227, 162, 227, 124, 227, 170, 76, 170, 12, 174, 137, 53, 168};
    const uint8_t* bid = main->getBuildId();
    if (!bid || memcmp(bid, id, sizeof(id))) { h.status = 2; return; }
    gBase = main->range().start();
    if (!sigs(kSigs)) { h.status = 3; return; }
    if (!sigs(kSigsB2)) { h.status = 4; return; }
    if (!installRange(main, 0, kB2End)) { h.status = 5; return; }
    if (!sigs(kSigsMulti)) { h.status = 6; return; }
    if (!installRange(main, kB2End, kMultiEnd)) { h.status = 7; return; }
    if (!sigs(kSigsV0)) { h.status = 8; return; }
    uintptr_t site = gBase + kOrder[kPerfect];
    uint32_t bl = *reinterpret_cast<const uint32_t*>(site);
    intptr_t imm = intptr_t(int32_t(bl << 6) >> 6) * 4;
    intptr_t dist = intptr_t(reinterpret_cast<uintptr_t>(kEntries[kPerfect])) - intptr_t(site);
    if ((bl & 0xFC000000) != 0x94000000 || uintptr_t(intptr_t(site) + imm) != gBase + oPerfectTarget ||
        !(dist > -(intptr_t(1) << 27) && dist < (intptr_t(1) << 27))) { h.status = 9; return; }
    groove_probe_perfect_target = gBase + oPerfectTarget;
    if (!installRange(main, kMultiEnd, kSites)) { h.status = 10; return; }
    h.status = 0x100;
}
