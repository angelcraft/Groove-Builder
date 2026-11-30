// GE-154 phase 2 (Grok): inert RAM-only probe entries. At hook entry only x9-x17 and NZCV are written (AAPCS64
// caller-saved temporaries / IP0-IP1, dead at a function entry and at a BL call site, the same assumption the A/B
// handlers rely on). x0-x8, x18-x30, SP, all SIMD/FP registers, FPCR and FPSR reach the original code unchanged.
// No stack bytes, no svc, no calls. A sample whose SP is not inside the current nn::os::ThreadType stack (or no
// ThreadType) only increments the site's invalid counter. Record (groove_probe + 224 + 64*idx):
//   +0 count  +8 invalid  +16 n64k  +24 minFree64k  +32 n1m  +40 minFree1m  +48 nOther  +56 minFreeOther
.macro ATOMIC_INC addr
1:  ldxr x12, [\addr]
    add x12, x12, #1
    stxr w15, x12, [\addr]
    cbnz w15, 1b
.endm

.macro PROBE idx, kind
.section .text.groove_probe_entry_\idx,"ax",%progbits
.global groove_probe_entry_\idx
.type groove_probe_entry_\idx,%function
.p2align 2
groove_probe_entry_\idx:
    mov x9, sp
    adrp x10, groove_probe+(224+\idx*64)
    add x10, x10, :lo12:groove_probe+(224+\idx*64)
    mrs x11, tpidrro_el0
    cbz x11, 50f
    ldr x11, [x11, #0x1f8]
    cbz x11, 50f
    ldp x12, x13, [x11, #0x50]       // nn::os::ThreadType (SDK 21.4): +0x50 running stack base, +0x58 size
    adds x14, x12, x13
    b.cs 50f
    cmp x9, x12
    b.lo 50f
    cmp x9, x14
    b.hs 50f
    sub x16, x9, x12                 // free bytes below the entry SP
    add x11, x10, #48                // class: other
    cmp x13, #0x10, lsl #12
    b.ne 20f
    add x11, x10, #16                // class: 64 KiB
    b 21f
20: cmp x13, #0x100, lsl #12
    b.ne 21f
    add x11, x10, #32                // class: 1 MiB
21: add x17, x11, #8
22: ldxr x12, [x17]                  // minFree = min(minFree, free)
    cmp x16, x12
    b.hs 23f
    stxr w15, x16, [x17]
    cbnz w15, 22b
    b 24f
23: clrex
24: ATOMIC_INC x11                   // class count
    b 90f
50: add x11, x10, #8
    ATOMIC_INC x11                   // invalid
90: ATOMIC_INC x10                   // count, last
.if \kind == 0
    adrp x16, groove_probe_backup+(\idx*20)
    add x16, x16, :lo12:groove_probe_backup+(\idx*20)
    br x16                           // relocated original instruction(s), then back into the game function
.else
    adrp x16, groove_probe_perfect_target
    ldr x16, [x16, :lo12:groove_probe_perfect_target]
    br x16                           // original BL callee; x30 already = site + 4
.endif
.size groove_probe_entry_\idx,.-groove_probe_entry_\idx
.endm

PROBE 0,0
PROBE 1,0
PROBE 2,0
PROBE 3,0
PROBE 4,0
PROBE 5,0
PROBE 6,0
PROBE 7,0
PROBE 8,0
PROBE 9,0
PROBE 10,0
PROBE 11,0
PROBE 12,0
PROBE 13,0
PROBE 14,0
PROBE 15,0
PROBE 16,0
PROBE 17,0
PROBE 18,0
PROBE 19,0
PROBE 20,0
PROBE 21,0
PROBE 22,0
PROBE 23,0
PROBE 24,0
PROBE 25,0
PROBE 26,0
PROBE 27,0
PROBE 28,0
PROBE 29,0
PROBE 30,0
PROBE 31,0
PROBE 32,0
PROBE 33,0
PROBE 34,0
PROBE 35,0
PROBE 36,0
PROBE 37,1
PROBE 38,0
.section .note.GNU-stack,"",%progbits
