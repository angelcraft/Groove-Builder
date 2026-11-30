// GE-154 phase 2 (Grok): INERT stack probe profile. Installs exactly the 39 A/B sites in the A/B order with the
// same signature gates and fail-closed group boundaries, but every hook only samples the stack pointer and then
// continues in the original code (trampoline backup / original BL callee). No game state is read beyond the
// current thread's nn::os::ThreadType stack fields, no game memory is written, no A/B adoption, no saves.
// Samples stay in module RAM. Only at V0 MapInit, on a thread whose stack bounds were verified with >= 192 KiB
// free, the table is written to ht3sd:/groove-diag/log/stack_probe.bin, and only if
// ht3sd:/groove-diag/profile.txt is exactly "groove-diag/1\n". A sample is a measurement, not a bound.
#include <cstdint>
#include <cstring>
#include <hk/hook/Trampoline.h>
#include <hk/ro/RoUtil.h>
#include <nn/fs/fs_Directories.h>
#include <nn/fs/fs_Files.h>
#include <nn/fs/fs_Mount.h>
#include <nn/fs/fs_Types.h>
#include "sigs.hpp"

namespace {
constexpr int kSites = 39, kPerfect = 37, kTrigger = 38;
// Exactly the A/B install order (installB2, installMulti, installV0 of main.cpp under GROOVE_AB_ONLY).
constexpr uint32_t kOrder[kSites] = {
    0x2AB5F0, 0x2ABA50, 0x2ABEB0, 0x2AC310, 0x2AC750, 0x4291A0, 0x4291D0, 0x429200, 0x429230, 0x429260,
    0x420C40, 0x420C70, 0x420CA0, 0x420CD0, 0x420D00, 0x509640, 0x5096F0,              // B2, H-B2 last
    0x4207F0, 0x420720, 0x4202C0,                                                      // R21, ctor last
    0x1CE200, 0x1D2CC0, 0x1CBCA0, 0x1CD4E0, 0x1CC420, 0x3F70, 0x1D3130, 0x48B0, 0x4A30, 0x4A70,
    0x4890, 0x4860, 0x137050, 0x1D39D0, 0x1D38A0, 0x3D60, 0x2064A0, 0x206A54, 0x1CD9A0}; // V0, MapInit last
constexpr int kB2End = 17, kMultiEnd = 20;
constexpr uintptr_t oPerfectTarget = 0x2CC0;
constexpr char kTag[] = "groove-diag/1\n";
constexpr const char* kMount = "ht3sd";
constexpr const char* kProfile = "ht3sd:/groove-diag/profile.txt";
constexpr const char* kLogDir = "ht3sd:/groove-diag/log";
constexpr const char* kOut = "ht3sd:/groove-diag/log/stack_probe.bin";
}

struct ProbeSite {  // written only by probe_entries.S (exclusive load/store)
    uint64_t count, outOfRange, maxDepth, minFree, sizeMask, qmMaxDepth, qmMinFree, maxDepthStackSize;
};
struct ProbeHeader {
    char magic[8];
    uint32_t version, sites, installed, status;
    uint64_t flushes, fsDepthFirst, fsDepthMax, lastFlushFree;
    uint32_t lastMode, paintOverflow;
    uint64_t cntfrq;
};
static_assert(sizeof(ProbeSite) == 64 && sizeof(ProbeHeader) == 72);
static_assert(sizeof(hk::hook::detail::TrampolineBackup) == 20, "probe_entries.S assumes 20-byte backups");
constexpr size_t kHeaderBytes = 80, kOffsetsBytes = 160, kFileBytes = kHeaderBytes + kOffsetsBytes + kSites * 64;

extern "C" {
__attribute__((used, retain, visibility("default"), aligned(64))) ProbeSite groove_probe_sites[kSites];
__attribute__((used, retain, visibility("default"))) ProbeHeader groove_probe_header;
__attribute__((used, retain, visibility("default"))) uintptr_t groove_probe_perfect_target;
// Static trampoline backups (Hakkun pool section, mapped RW by the loader). Index = install order; 37 is unused.
__attribute__((used, retain, aligned(16))) section(.text.trampolines_static)
constinit hk::hook::detail::TrampolineBackup groove_probe_backup[kSites];
#define X(i) void groove_probe_entry_##i();
X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11) X(12) X(13) X(14) X(15) X(16) X(17) X(18) X(19)
X(20) X(21) X(22) X(23) X(24) X(25) X(26) X(27) X(28) X(29) X(30) X(31) X(32) X(33) X(34) X(35) X(36) X(37) X(38)
#undef X
}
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
        groove_probe_header.installed = i + 1;
    }
    return true;
}
}

// status: 1 no main, 2 build id, 3 kSigs, 4 B2 sigs, 5 B2 install, 6 Multi sigs, 7 Multi install, 8 V0 sigs,
//         9 perfect BL range/target, 10 V0 install, 0x100 all 39 installed (inert).
extern "C" void hkMain() {
    auto& h = groove_probe_header;
    memcpy(h.magic, "GRVPRB01", 8);
    h.version = 1; h.sites = kSites;
    for (auto& s : groove_probe_sites) s.minFree = s.qmMinFree = ~0ull;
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

// ------------------------------------------------------------------ flush (V0 MapInit only, verified guard)
namespace {
struct Fs {
    nn::Result (*MountSdCard)(const char*);
    nn::Result (*CreateDirectory)(const char*);
    nn::Result (*CreateFile)(const char*, long);
    nn::Result (*OpenFile)(nn::fs::FileHandle*, const char*, int);
    nn::Result (*ReadFile)(nn::fs::FileHandle, long, void*, unsigned long);
    nn::Result (*WriteFile)(nn::fs::FileHandle, long, const void*, unsigned long, const nn::fs::WriteOption&);
    nn::Result (*GetFileSize)(long*, nn::fs::FileHandle);
    void (*CloseFile)(nn::fs::FileHandle);
} gFs{};
const char* const kFsNames[] = {
    "_ZN2nn2fs11MountSdCardEPKc", "_ZN2nn2fs15CreateDirectoryEPKc", "_ZN2nn2fs10CreateFileEPKcl",
    "_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci", "_ZN2nn2fs8ReadFileENS0_10FileHandleElPvm",
    "_ZN2nn2fs9WriteFileENS0_10FileHandleElPKvmRKNS0_11WriteOptionE", "_ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE",
    "_ZN2nn2fs9CloseFileENS0_10FileHandleE"};
static_assert(sizeof(Fs) == sizeof(kFsNames));
int gState = 0, gMountTries = 0;  // 0 untried, 1 ready, -1 disabled for this boot
uint64_t gLastFlush = 0;
alignas(16) uint8_t gOut[kFileBytes];

bool ready() {
    if (gState) return gState > 0;
    auto* slots = reinterpret_cast<uintptr_t*>(&gFs);
    for (size_t i = 0; i < sizeof(kFsNames) / sizeof(kFsNames[0]); i++)
        if (!(slots[i] = hk::ro::lookupSymbol(kFsNames[i]))) { gState = -1; return false; }
    if (gFs.MountSdCard(kMount).IsFailure()) { if (++gMountTries >= 3) gState = -1; return false; }
    nn::fs::FileHandle f{};
    if (gFs.OpenFile(&f, kProfile, nn::fs::OpenMode_Read).IsFailure()) { gState = -1; return false; }
    char c[sizeof(kTag) - 1]; long n = 0;
    bool owned = gFs.GetFileSize(&n, f).IsSuccess() && n == long(sizeof(c)) && gFs.ReadFile(f, 0, c, sizeof(c)).IsSuccess() &&
                 !memcmp(c, kTag, sizeof(c));
    gFs.CloseFile(f);
    if (!owned) { gState = -1; return false; }
    gFs.CreateDirectory(kLogDir);  // 0x402 when it exists
    gState = 1;
    return true;
}
bool writeOut() {
    memcpy(groove_probe_header.magic, "GRVPRB01", 8);
    groove_probe_header.version = 1; groove_probe_header.sites = kSites;
    memcpy(gOut, &groove_probe_header, sizeof(ProbeHeader));
    for (int i = 0; i < kSites; i++) memcpy(gOut + kHeaderBytes + 4 * i, &kOrder[i], 4);
    for (int i = 0; i < kSites; i++) {
        uint64_t v[8];
        for (int k = 0; k < 8; k++) v[k] = __atomic_load_n(&reinterpret_cast<uint64_t*>(&groove_probe_sites[i])[k], __ATOMIC_RELAXED);
        memcpy(gOut + kHeaderBytes + kOffsetsBytes + 64 * i, v, 64);
    }
    nn::fs::FileHandle f{};
    if (gFs.OpenFile(&f, kOut, nn::fs::OpenMode_Write | nn::fs::OpenMode_Append).IsFailure()) {
        gFs.CreateFile(kOut, 0);
        if (gFs.OpenFile(&f, kOut, nn::fs::OpenMode_Write | nn::fs::OpenMode_Append).IsFailure()) return false;
    }
    bool ok = gFs.WriteFile(f, 0, gOut, kFileBytes, nn::fs::WriteOption::CreateOption(nn::fs::WriteOptionFlag_Flush)).IsSuccess();
    gFs.CloseFile(f);
    return ok;
}
__attribute__((noinline)) bool flushOnce() { return ready() && writeOut(); }
constexpr uint64_t kPattern = 0xC3A55A3CC3A55A3Cull;
constexpr size_t kPaint = 0x10000, kGap = 0x100;
}

// Called from the MapInit probe entry with all argument registers saved, only when the verified free stack of the
// current thread is >= 192 KiB (mode 1: ThreadType bounds; mode 2: svcQueryMemory region <= 1 MiB + 64 KiB).
// Mode 1 paints 64 KiB below the current SP before any FS call and scans it afterwards (sampled FS depth).
extern "C" __attribute__((used, visibility("default"))) void groove_probe_flush(uint64_t freeBytes, uint64_t mode) {
    if (gState < 0 || freeBytes < 0x30000 || (mode != 1 && mode != 2)) return;
    uint64_t now, frq;
    asm volatile("mrs %0, cntpct_el0" : "=r"(now));
    asm volatile("mrs %0, cntfrq_el0" : "=r"(frq));
    if (gLastFlush && now - gLastFlush < frq * 5) return;  // at most every 5 s
    gLastFlush = now;
    auto& h = groove_probe_header;
    h.cntfrq = frq; h.lastFlushFree = freeBytes; h.lastMode = uint32_t(mode); h.flushes++;
    uintptr_t sp;
    asm volatile("mov %0, sp" : "=r"(sp));
    volatile uint64_t* lo = reinterpret_cast<volatile uint64_t*>((sp - kGap - kPaint) & ~uintptr_t(15));
    const bool paint = mode == 1;
    if (paint) for (size_t k = 0; k < kPaint / 8; k++) lo[k] = kPattern;
    bool first = gState == 0;
    bool ok = flushOnce();
    if (paint) {
        size_t k = 0;
        while (k < kPaint / 8 && lo[k] == kPattern) k++;
        uint64_t depth = sp - reinterpret_cast<uintptr_t>(lo + k);
        if (k == 0) h.paintOverflow++;
        if (first) h.fsDepthFirst = depth;
        if (depth > h.fsDepthMax) h.fsDepthMax = depth;
        if (ok) writeOut();  // second write carries the depth measured on the first one
    }
}
