# The second code region above 0xa2000 — the COM stack that was hidden (8R0907379BG)

The pack's `CODE_HI=0xa2000` was too small. There is a **large second code region** — file
`0xbb045`–`0x105e61` (~230 KB, ~500 ARM functions + Thumb islands) — that the reproduce pipeline
excluded as DATA. It holds the AUTOSAR-COM signal-deserialization / RX-processing stack: the code
that turns received CAN frames into the signal buffers the app reads, including the 4 decel
channels. Because this code was never disassembled, every CAN-frame→buffer binding looked
"runtime/index-driven only" and prior sessions concluded (wrongly) that a bench dump was needed.
It is statically closable; the code was simply invisible.

## Proof (static, `decode/second_code_segment.py`)
- ARM prologues (`e92d….` with LR) and epilogues (`e8bd….` with PC) above `0xa2000` cluster at
  **file-offset residue 1** (500 each) — not residue 0 like the main segment. Coherent ARM
  disassembles only at that residue (e.g. file `0xfa239` = `e92d4ff0` = `push {r4-r11,lr}`, a real
  function that pops and returns 0x318 bytes later).
- **True VMA = file offset + 3.** Absolute references from seg1/config into this region resolve
  only with delta +3: `0x67ed0→0xbc5f8`, `0x10ce01→0x10002c`, `0x10ec5b→0x10071c` (each points at a
  real prologue at `value-3`). The +3 is a reconstruction shift introduced between the config
  tables and this region when the `.sgo` was unpacked; PC-relative branches are unaffected (they
  survive a uniform shift), and RAM data pointers are absolute.

## Integration (`EspSeg2.java`, wired into `reproduce.sh` as step 04b/04c)
Runs after `04_fix` (which clears code units in `0xa2000-0x110000`, so it must come after):
1. Split the DATA block at `SEG2_START=0xbb045`.
2. `moveBlock(+3)` so the region loads at VMA `0xbb048…` and ARM decodes 4-aligned.
3. Create a function at every ARM prologue (500, 0 failed).
3b. **(2026-10-01) Also create a function at every Thumb prologue** (`B5xx` = `push {..,lr}`) in the
   unclaimed bytes, disassembled as Thumb. This recovers the "Thumb islands" the ARM-only pass left as
   degraded/garbage decompiles — **+103 Thumb functions** in seg2 (581 prologues scanned). These hold
   the KWP2000 diagnostic handlers (incl. the TP2.0/KWP dispatch + SecurityAccess path) that were
   previously invisible. `EspSeg2.java` is now ARM+Thumb and idempotent (re-run skips the block move).
4. `04c` re-analyzes so references from seg2 resolve — the CAN trace becomes a normal xref walk.
The two-block layout (seg1/config at delta 0, seg2 at delta +3) makes every cross-reference
resolve: seg1↔seg2 calls (PC-relative) and absolute RAM refs both come out correct.

## What it holds
KWP2000 handlers and a set of table-driven message deserialisers, for example `FUN_000f9948` (four phases, received pool `0x405668`, message
block `0x40542c`). Those drivers have no reference anywhere in flash; they are called through RAM pointers set at start-up.
Of the brake requests, none passes through this region (`decel_paths.md` §2).

## Configuration
`CODE_HI` in `ecu.conf`/`variant.conf` is annotated: real code extends to about `0x106000`.
