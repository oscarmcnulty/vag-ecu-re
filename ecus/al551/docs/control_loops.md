# AL551 TCU — key control loops & tuning levers (8R0927158AM SW1003)

Addresses in `8R_full_flash.bin` (Q5). Decompile corpus: `analysis/decompiles_r/` (10408 fns,
99.9% of live bytes accounted). CAN architecture: `../../analysis/al551_can_arch.md`.

## Decompilation status
- 10408 functions, 99.0% clean decompile (0 bogus/fail after pruning), 99.9% of non-erased
  bytes accounted for, **0 code-candidate gaps** (no undefined bytes look like code).
- RX/COM layer is a function-pointer-driven RTE: frames land in databufs `0xfff91ae8+`, then
  per-signal accessor functions read them; main dispatch is indirect via `PTR_FUN_*` RAM
  pointers. Static traces reach the accessors; the full loop needs dispatch resolution.

## 1. Shift points  (primary lever)
- **Upshift RPM-ceiling map pack: `0x1d3000`–`0x1e1200`** (~55 KB). Each map is **0x18C bytes**
  (a per-gear throttle→shift curve); maps are grouped into **drive-program sets** with a
  `0x4a4`-byte gap between sets. The recurring internal rpm axis is `[1340 2015 3000 3770 4885
  6300 7500]` and the curve outputs top out at the **stock 6300 / 7500 rpm ceiling**.
- To raise the shift RPM (as 034/IE do, 6300→~7200), raise the `6300`/`7500` output cells.
  6300 appears ~900× across `0x1d3000`–`0x1e1200`; lower-ceiling variants use `6250/6200/6367`.
- Accessed by the shift engine via base+offset (maps are not individually pointer-referenced).

## 2. Engine-torque limit  (`GE_Langfr_Schutzmom`)
The gearbox sends the engine a continuous torque limit in Getriebe_03 (CAN 0x102, bits 32-41, 1 Nm/bit,
enable bit 12). It is 610 Nm at the gearbox input in every forward gear.

**Calculation**, `tq_protection_calc` `FUN_000ca662` (configuration pointer RAM `0xfff8484c` -> `0x18236c`):
1. Take the smallest of the per-gear limit, the per-shift limit and the gear x turbine-speed map.
2. Divide by the converter's torque multiplication (`FUN_000caffa`), giving the limit at the engine.
3. Apply the slip, special-state and over-temperature limits and the final cap. Result in RAM `0xfff84b2c`.
4. `can_calc_langfr_schutzmom` `FUN_00146b1c` takes the minimum with two further limits, adds the engine's
   drag torque and writes the CAN value to `0xfff958d0`.

| calibration | content | effect in this calibration |
|---|---|---|
| `0x19a348` | per gear, 10 values: index 0 (reverse) 455 Nm, all others 610 Nm | **the active limit** |
| `0x19a3b0` | per shift, 10 x 10 | 1300 Nm (no limit) or 150 Nm. In the logs the limit drops to about 94-150 Nm while 1st or reverse engages |
| `0x19a360` | gear x turbine speed | 1300 Nm throughout, no limit |
| `0x19684a` | final cap | 1300 Nm, no limit |
| `0x19a480` | 4 x 4, used once slip is detected in a steady gear | 400 / 425 / 510 / 680 Nm |
| `0x19ad9c`, `0x19adc4`, `0x19adec` | over temperature (axis 175-181, unit not traced) | 1000 falling to 180 Nm |
| `0x19172c` | second limit, fixed value (`FUN_001478a8`) | 800 Nm |
| `0x191cec` | output-torque map for the second limit | 65535 throughout, switched off |
| `0x190f50`, `0x190f52` | third limit: start value and curve (`FUN_0007f716`) | 3000 Nm start value, curve 500 falling to 0 Nm. Its input is not traced; it did not act in the logged drives |

**Checked on the car.** In 17 logged segments, `GE_Langfr_Schutzmom` minus `MO_Mom_Verlust` is 610 Nm at
the 5th, 50th and 95th percentile with the converter at equal speeds (11,798 samples, 2nd gear and up).
With the converter slipping it is lower, because the converter multiplies the engine's torque:

| turbine / engine speed | limit at the engine |
|---|---|
| 0 (standstill) | 361 Nm |
| 0.3 | about 428 Nm |
| 0.5 | about 475 Nm |
| 0.7 | about 543 Nm |
| 0.9 and above | 610 Nm |

**Shift intervention.** `GE_MMom_Soll` (Getriebe_01) is a separate, short reduction. In the logs it was
enabled only while a shift was running.

**In the engine** (Simos 8.5): `801a55f4` stores the limit in `d0007b98`, `800e99b4` puts it in
`d000737c`, and `801006d0` takes it as a minimum in the torque path. None of
these functions raises a fault when the limit acts. If the gearbox frames are lost, `800e99b4` uses its own maps instead
(`0x800617ac` / `0x8006182c` / `0x800618ac`, at most 448 Nm).

**The 10 x 8 maps at `0x1b0bf4`-`0x1b2ff7` are not torque limits.** They are selected per shift by
`FUN_000b69d4` / `FUN_0010ca26` / `FUN_000deb16`; the RAM cells `0xfff8c814/81c/824` hold the selected
index and map pointer, not a torque. Layout: `[0, 8, 0, 10]`, 8-point axis (22...203 in most), 10-point torque axis
(-60...600 Nm), 80 values that rise with torque and fall along the 8-point axis. That is the shape of a
clutch-pressure characteristic, but the unit is not traced. Their torque axis ends at 600 Nm, so
raising the limit above that needs these maps checked as well.

## 3. CHARISMA (drive program)  → selects the map set
- CHARISMA = Audi drive-select program; arrives on `Charisma_01` (CAN 0x385, RX). The TCU
  echoes `GE_Charisma_FahrPr/Status/Umschaltung` in `Getriebe_04`.
- Mechanism: the drive program is an **index into the shift-map pack** (§1) — each program
  (Comfort/Auto/Dynamic/Efficiency/manual) points the shift engine at a different set (the
  `0x4a4`-separated blocks), so the same throttle→RPM lookup yields earlier/later shifts per
  mode. So CHARISMA does not
  change the maps — it **chooses which set of shift/pressure maps is active**; tuning a mode
  means editing that mode's set.

## Reproduce / labels
`ecus/al551/reproduce.sh` (SuperH:BE:32:SH-2A). Confirmed names in
`analysis/symbols_merged.csv` (CAN layer + these map regions), applied via ApplySymbols.
Open items: resolve the RTE dispatch (PTR_FUN_* tables) to bind each RX signal to its
consumer, and pin the exact per-program set count / gear index of the shift & torque packs.

## Update — precise structure + dispatch resolution (2026-08-21)
- **Shift-curve record = 0x1C bytes** (7-pt input axis + 7-pt output), sharing the rpm axis
  `[1340 2015 3000 3770 4885 6300 7500]`. Curves are grouped into blocks (stride 0x18C ≈ 14
  curves) across `0x1d3000`–`0x1e1200`, and located via the **shift-map registry** `0x05c778`
  (114 pointers, stride 0x18C) inside the descriptor region `0x05bff0`–`0x05c9xx`.
- **RTE dispatch is statically resolvable** (not runtime/emulation): the `PTR_FUN_*` call
  targets are flash-resident pointers. `analysis/dispatch_resolved.csv` resolves **12,930
  pointer sites → 6,613 target functions** (PTR_FUN_00xxxxxx → u32[0xxxxxxx]). This makes the
  full CAN-RX→shift/torque call graph traceable statically — the remaining work is walking
  those edges to bind each RX signal and pin each map cell's gear/program coordinate.

## Calibration access tree + honest tracing boundary (2026-08-21)
- The whole calibration is a generated descriptor tree. **Master group table `0x5fcac`** (37
  groups) → each group is a pointer table (e.g. `0x5b7a0` = 1884 ptrs) → cal objects (scalars,
  axes, maps). The shift-map registry `0x05c778` and the shift/torque map data hang off this tree.
- RAM base pointers (e.g. `0xfff91a68`) are set at init from **flash config structs passed by
  the caller** (`rte_slot_manager_init` @0x71428: `_DAT_fff91a68 = param_1`). So the chain is
  statically resolvable caller-by-caller (no boot emulation needed) — but it is a deep,
  generated tree and several framework functions decompile with unrecovered register-arg
  conventions, so exhaustive per-cell labeling is a large graph-walk.

### What is directly tuning-actionable NOW (addresses in the 8R image)
| lever | where | how to tune |
|-------|-------|-------------|
| Upshift RPM ceiling | `0x1d3000`–`0x1e1200`, `6300`/`7500` cells (~900×) | raise to ~7200 to lift shift RPM |
| Shift curves | `0x1C`-byte records (7-pt in / 7-pt out), rpm axis `[1340..7500]` | reshape per-gear shift thresholds |
| Engine-torque limit | `0x19a348` (per gear, Nm) | see §2; the pressure side ends at 600 Nm |
| Drive-program (CHARISMA) | descriptor-group / registry index | selects which shift/pressure set is active |

### Remaining (bounded graph-walk, enabled by dispatch_resolved.csv)
Bind each of the 40 RX signals to its consumer; pin the exact drive-program RAM variable that
indexes the registry; label each shift/torque cell's gear+program coordinate. Statically
tractable via the corpus + `dispatch_resolved.csv` + resolving RAM bases from caller configs.

## CORRECTION + verified shift architecture (agent trace, 2026-08-21)
**IMPORTANT axis correction:** in each `0x1C`-byte shift record, `u16[0..6]` is the **input
X-axis** and `u16[7..13]` is the **output column**. The tuple `[1340 2015 3000 3770 4885 6300
7500]` is the *input axis* (byte-identical across all 318 records, stride 0x18C) — so **6300/
7500 are the top input-axis breakpoints, NOT the tunable output cells.** The value the map
commands is the **paired output column** (e.g. input `7500`→output `~7250/6000/1580` depending
on the map). To change shift behaviour you edit the **output column** of the relevant record;
the "rpm ceiling" is where a curve saturates at the 7500 input breakpoint. (Supersedes the
earlier "raise the 6300 cells" note above.)

**Verified shift control structure** (read from decompiled C):
- Periodic **scheduler task table `0x141700`–`0x141838`**: `(RAM ctx_ptr, handler_fn)` u32 pairs;
  each handler is a per-cycle state machine on its own RAM context.
- `gear_ratio_monitor_step` `FUN_0012fe7e` (ctx `0xfff954e4`): ratio = `out*3000/(in<<2)` over 6
  gear speeds. Inputs: output-shaft speed `0xfff95524`, six input/turbine speeds
  `0xfff95518..0xfff95522`. Reset/recompute: `FUN_0012fcc4`.
- `gear_detect_plausibility` `FUN_00133aee` (ctx `0xfff8e578`): actual-gear detection via ratio
  vs tolerance bands; ASIL `~`-complement redundant speed copies.
- `gear_to_shift_element` `FUN_0012e1b2`: gear 1..5 → shift-element bitmask.
- Registry `0x5c778` (+ parallel copy `0x189504`); master `0x5fcac` (37 groups). **RAM bases are
  const-installed by init stubs** (e.g. `FUN_00115848: *0xfff84a00 = 0x5b7a0`) — so the RAM
  function-pointer/base indirection IS statically resolvable by reading those stubs.

**Still open (needs the init-stub resolution):** the generic curve interpolator, the current-gear
/ pedal-load / target-gear RAM globals, and the shift-command function.

## Corrected shift-RPM tuning target (data-verified)
318 shift curves share the input axis `[1340 2015 3000 3770 4885 6300 7500]`; the **output
column** is the commanded value. Output-max distribution: **7250 rpm (174 curves)** = the
high-throttle shift threshold (the real "shift up at ~7250" lever), 6000 (42), 1580/1350
(62, low-throttle/eco early shifts). To raise shift RPM you edit the **7250 output cells**
(full inventory: `analysis/shift_curves.csv`), NOT the 6300/7500 input-axis breakpoints.

## CHARISMA — TRACED, and a correction (agent, verified)
**Full path verified:** CAN `0x385` Charisma_01 → COM engine → decoded byte `0xfff89454`
(`rx_get_charisma_fahrpr` `FUN_0009fe28`) → periodic gather `FUN_00141b9c` writes ctx
`0xfff95172` → scheduler handler `FUN_0012e1b2` latches `0xfff95175` → `FUN_0012e164` →
`can_tx_setsig_getriebe_04` `FUN_0008ba62` packs **Getriebe_04.GE_Charisma_FahrPr (0x441 bit24)**.

**CORRECTION (supersedes §3 "CHARISMA selects the map set"):** exhaustive pool-reference
enumeration shows the drive-program variable's ONLY consumers are this echo path. **No verified
code indexes the shift-map tree (`0x5fcac`/`0x5c778`) by the drive-program variable** on this
image. Shift/torque map selection is **condition-indexed (gear × throttle × temp/state)** via the
descriptor tree, not a direct CHARISMA-program index. So on this SW the drive-program is
received/latched/echoed but is NOT a shift-program set selector. (Plausible: the sport shift
program on this torque-converter auto is chosen by the **gear-lever D/S position (Waehlhebel)**,
a separate input — not yet confirmed.) Earlier §3 was an inference, not borne out by dataflow.
