// GE-154 phase 2 (Grok): inert probe entries. At hook entry only x9-x17 and NZCV are used (AAPCS64 caller-saved
// scratch at a function boundary); x0-x8, x18-x30, SP and all SIMD registers reach the original code unchanged.
// Normal path: 0 bytes of stack. Out-of-range path: 96 bytes (svcQueryMemory buffer + saved x0-x2/x8/x18).
// MapInit with a verified >= 192 KiB free stack: 240-byte save frame + groove_probe_flush.
.macro ATOMIC_MAX base, off, val, t1, t2, done
    add x11, \base, #\off
1:  ldxr \t1, [x11]
    cmp \val, \t1
    b.ls 2f
    stxr w14, \val, [x11]
    cbnz w14, 1b
    b \done
2:  clrex
.endm

.macro PROBE idx, kind, flush
.section .text.groove_probe_entry_\idx,"ax",%progbits
.global groove_probe_entry_\idx
.type groove_probe_entry_\idx,%function
.p2align 2
groove_probe_entry_\idx:
    mov x9, sp
    mov x16, xzr
    mov x17, xzr
    adrp x10, groove_probe_sites+(\idx*64)
    add x10, x10, :lo12:groove_probe_sites+(\idx*64)
10: ldxr x11, [x10]
    add x11, x11, #1
    stxr w12, x11, [x10]
    cbnz w12, 10b
    mrs x11, tpidrro_el0
    ldr x11, [x11, #0x1f8]
    cbz x11, 50f
    ldp x12, x13, [x11, #0x50]       // nn::os::ThreadType (SDK 21.4): +0x50 running stack, +0x58 size
    adds x14, x12, x13
    b.cs 50f
    cmp x9, x12
    b.lo 50f
    cmp x9, x14
    b.hs 50f
    sub x15, x14, x9                 // depth in use at entry
    sub x16, x9, x12                 // free below SP
    mov x17, #1
    add x11, x10, #16
20: ldxr x12, [x11]
    cmp x15, x12
    b.ls 21f
    stxr w14, x15, [x11]
    cbnz w14, 20b
    str x13, [x10, #56]
    b 22f
21: clrex
22: add x11, x10, #24
23: ldxr x12, [x11]
    cmp x16, x12
    b.hs 24f
    stxr w14, x16, [x11]
    cbnz w14, 23b
    b 25f
24: clrex
25: mov x12, #1
    cmp x13, #0x10, lsl #12
    b.eq 26f
    mov x12, #2
    cmp x13, #0x100, lsl #12
    b.eq 26f
    mov x12, #4
26: add x11, x10, #32
27: ldxr x14, [x11]
    orr x14, x14, x12
    stxr w15, x14, [x11]
    cbnz w15, 27b
    b 90f
50: add x11, x10, #8
51: ldxr x12, [x11]
    add x12, x12, #1
    stxr w14, x12, [x11]
    cbnz w14, 51b
    sub sp, sp, #96
    stp x0, x1, [sp, #48]
    stp x2, x8, [sp, #64]
    str x18, [sp, #80]
    mov x0, sp
    add x2, sp, #96
    svc #0x6                         // svcQueryMemory(info, -> pageinfo, address = entry SP)
    mov w15, w0
    ldp x12, x13, [sp]               // region base, size
    ldr w14, [sp, #16]               // MemoryState
    ldp x0, x1, [sp, #48]
    ldp x2, x8, [sp, #64]
    ldr x18, [sp, #80]
    add sp, sp, #96
    mov x9, sp
    mov x16, xzr                     // the kernel may not preserve x9-x17: no guard unless re-derived below
    mov x17, xzr
    cbnz w15, 90f
    adrp x10, groove_probe_sites+(\idx*64)
    add x10, x10, :lo12:groove_probe_sites+(\idx*64)
    adds x11, x12, x13
    b.cs 90f
    cmp x9, x12
    b.lo 90f
    cmp x9, x11
    b.hs 90f
    sub x15, x11, x9
    // mask: bit 3 = QueryMemory sample, bits 32+ = 1 << (32 + (state & 31))
    and x14, x14, #31
    add x14, x14, #32
    mov x16, #1
    lsl x16, x16, x14
    orr x16, x16, #8
    add x11, x10, #32
52: ldxr x14, [x11]
    orr x14, x14, x16
    stxr w17, x14, [x11]
    cbnz w17, 52b
    sub x16, x9, x12                 // free below SP (QueryMemory region)
    mov x17, xzr
    ATOMIC_MAX x10, 40, x15, x14, x17, 53f
53: add x11, x10, #48
54: ldxr x14, [x11]
    cmp x16, x14
    b.hs 55f
    stxr w17, x16, [x11]
    cbnz w17, 54b
    b 56f
55: clrex
56: mov x17, xzr
    cmp x13, #0x110, lsl #12         // only a region of at most 1 MiB + 64 KiB may serve as a flush guard
    b.hi 57f
    mov x17, #2
    b 90f
57: mov x16, xzr
90:
.if \flush
    cmp x16, #0x30, lsl #12          // verified free >= 192 KiB
    b.lo 91f
    sub sp, sp, #240
    stp x0, x1, [sp]
    stp x2, x3, [sp, #16]
    stp x4, x5, [sp, #32]
    stp x6, x7, [sp, #48]
    stp x8, x18, [sp, #64]
    stp x29, x30, [sp, #80]
    stp q0, q1, [sp, #96]
    stp q2, q3, [sp, #128]
    stp q4, q5, [sp, #160]
    stp q6, q7, [sp, #192]
    sub x0, x16, #240
    mov x1, x17
    bl groove_probe_flush
    ldp q6, q7, [sp, #192]
    ldp q4, q5, [sp, #160]
    ldp q2, q3, [sp, #128]
    ldp q0, q1, [sp, #96]
    ldp x29, x30, [sp, #80]
    ldp x8, x18, [sp, #64]
    ldp x6, x7, [sp, #48]
    ldp x4, x5, [sp, #32]
    ldp x2, x3, [sp, #16]
    ldp x0, x1, [sp]
    add sp, sp, #240
91:
.endif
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

PROBE 0,0,0
PROBE 1,0,0
PROBE 2,0,0
PROBE 3,0,0
PROBE 4,0,0
PROBE 5,0,0
PROBE 6,0,0
PROBE 7,0,0
PROBE 8,0,0
PROBE 9,0,0
PROBE 10,0,0
PROBE 11,0,0
PROBE 12,0,0
PROBE 13,0,0
PROBE 14,0,0
PROBE 15,0,0
PROBE 16,0,0
PROBE 17,0,0
PROBE 18,0,0
PROBE 19,0,0
PROBE 20,0,0
PROBE 21,0,0
PROBE 22,0,0
PROBE 23,0,0
PROBE 24,0,0
PROBE 25,0,0
PROBE 26,0,0
PROBE 27,0,0
PROBE 28,0,0
PROBE 29,0,0
PROBE 30,0,0
PROBE 31,0,0
PROBE 32,0,0
PROBE 33,0,0
PROBE 34,0,0
PROBE 35,0,0
PROBE 36,0,0
PROBE 37,1,0
PROBE 38,0,1
.section .note.GNU-stack,"",%progbits
