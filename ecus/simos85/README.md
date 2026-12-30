# Simos 8.5 — Audi Q5 3.0 TFSI (8R0907551F)

First and reference ECU pack. The `core/` tooling is built against this target.

- **Vehicle:** Audi Q5 3.0 TFSI (EA837, MLB platform)
- **ECU:** Continental/Siemens SIMOS 8.5, project `S859300C`
- **MCU:** Infineon TC1796 (TriCore 1.3), little-endian
- **Load base:** `0x80000000` · `0xa00xxxxx` = uncached mirror of `0x800xxxxx` · file offset = `addr & 0x1FFFFFFF`
- **Ghidra language:** `tricore:LE:32:tc176x`
- **Software-ID block @ 0x80040000:** `8R0907551F`, `S8500L2000000`, `CTUC`

The driving goal is openpilot longitudinal + standstill on this car, so the ACC/cruise longitudinal path is the deepest-covered subsystem
here; the performance/tuning calibration is covered second.

## Where things are

### `maps/` — the findings

| file | topic |
|---|---|
| `acc_flow.md` | **the ACC path end to end**: received frames, cruise state machine, torque output, fault state (status 3) with all diagnoses, frames to the ESP |
| `low_speed_floors.md` | **what happens below 15 km/h**: the ESP withdraws ECD and the engine leaves the active state; what still works with that inhibit masked |
| `decel_limit_flow.md` | **the −3.0 / +2.0 m/s² limits** on the ACC_01 command and why reaching −3.0 latches a fault |
| `edit_targets.md` | the ACC calibration addresses in one table |
| `can_signal_map.md` | received and transmitted frames, how they were identified, checksum and counter checks |
| `dispatch_tables.md` | recovered function-pointer dispatch tables (the reason much of the CAN/ACC subsystem is unlinked by static call-graph analysis) |
| `fr_alignment.md` | Funktionsrahmen ↔ binary label alignment |
| `performance_maps.md` | the named + addressed performance/tuning maps |
| `tune_diff_analysis.md` | 3-way Original/Stage1/Stage2 diff: every changed cal block, attributed |
| `simos85.a2l` + `a2l_catalog.csv`, `a2l_symbols.csv` | the canonical calibration store and its generated projections |
| `cal_xref.csv`, `cal_ghidra_xref.csv`, `map_consumers.csv`, `perf_*.csv`, `diff_block_addrs.txt` | generated data behind the above |

### `analysis/` — method and machine-readable state

| file | topic |
|---|---|
| `RE_findings_checksum.md` | image layout, block CRCs, trailers, start condition |
| `flash_protocol.md` | reprogramming over UDS, as implemented in CBOOT |
| `uds_dispatch.md` | UDS services and data identifiers of the application |
| `mode09_calid_cvn.md` | CALID and CVN |
| `obd_read_feasibility.md` | why the flash cannot be read over OBD |
| `cal_read_method.md` | how code addresses calibration data and how to trace it |
| `symbols_merged.csv`, `function_entries.txt` | confirmed names; every function entry |
| `symbol_name_audit.md` | why machine-proposed names were removed |

Decompiles (`decompiles_r/` and friends) are **generated, gitignored** — regenerate with `reproduce.sh`.

## Memory map (2 MB OBD image)

| File offset | Vaddr | Content |
|---|---|---|
| 0x00000–0x1FFFF | 0x80000000 | SBOOT — **blank in OBD read** |
| 0x20000–0x33DFF | 0x80020000 | CBOOT: start-up, programming session |
| 0x40000–0x7FDFF | 0x80040000 | **Calibration** (Stage1/2 differ here) — `CAL_LO`/`CAL_HI` in `ecu.conf` |
| 0x80000–0x1FFDFF | 0x80080000 | Application (ASW) |

## Integrity

Every block stores a CRC-32 over itself (polynomial 0x04C11DB7, initial value 0, not reflected; for CAL at
`0x80040304`) and ends with an RSA-1024-sized trailer. An edited calibration needs a new CRC. CBOOT
also has SBOOT check each block, most likely the trailer. Details: `analysis/RE_findings_checksum.md`.

The flash cannot be read over OBD: neither the application nor CBOOT has a memory-read service, and no
CCP/XCP handler was found (`analysis/obd_read_feasibility.md`).

## Calibration map engine

- **Base registers** (the unlock that makes cal RE possible at all; recovered by
  `core/ghidra/FindBaseRegs.java`, applied by `SetBaseRegs.java`, init at `0x80030cca`):
  `a0 = 0xd0008000` (RAM small-data base), `a1 = 0xa0048000 → 0x80048000` (**calibration base**),
  `a8 = 0x80088800`. Master pointer/descriptor table @ `0x8008615c` (`a8 - 0x26a8`).
  Cal data is accessed base-register-relative (`[a1+off]`), so before this step Ghidra resolved ~23
  references into the cal region; after it, hundreds.
- **Readers:** 1-D Kennlinie `kl_interp_u16 @0x800a5f40` (+ `lookup_kennlinie_800a2cd0`); 2-D Kennfeld
  `kf_interp_u16 @0x800a5fc0` (bilinear, + `lookup_kennfeld_map_800a2e0c`). Maps are also reached
  through a **descriptor-table framework**: accessor `FUN_800a8ff0` (16-byte descriptors, `id*0x10` →
  data pointer), dispatch `FUN_801d977c`. Dimensions live in the descriptor metadata, not at the data
  pointer.
- The cal region is data-typed by `MarkCalData.java`, so "undefined bytes" in coverage reflect only real
  code.
- **`a0`/`a1`-relative gotcha:** `FindRefsTo`'s absolute reference database misses `a0`-relative RAM
  writes, but the decompiler resolves them (`DAT_d000xxxx`). For `d000xxxx` dataflow use decompile-grep,
  or the SymbolicPropogator `--range` pass in `FindRefsTo`.

## Recovered-knowledge persistence (source of truth)

The **A2L (`maps/simos85.a2l`) is the single committed source of truth** for calibration objects — maps,
curves and cal constants. Document every reverse-engineered object *directly in the A2L*: name it (FR
short-name where known), give it the right address, record layout, axis linkage and `COMPU_METHOD` scale
+ unit, and put provenance in the CHARACTERISTIC description string. Functions are a separate store —
the A2L describes calibration data, not code.

| Store | Role | Holds | Provenance |
|---|---|---|---|
| `maps/simos85.a2l` | **canonical (hand-edited)** | ASAP2 model of every cal object; INCA/CANape/WinOLS-native | each CHARACTERISTIC's description string |
| `analysis/symbols_merged.csv` | **canonical** | **confirmed** function/data names (`addr,name,type,comment,source`) | `source` ∈ {`verified`, `re-trace`, `fr-trace`} |
| `maps/a2l_symbols.csv` | generated | cal labels for Ghidra `ApplySymbols` | from the A2L (`core/maps/a2l_to_symbols.py`) |
| `maps/a2l_catalog.csv` | generated | flat CSV index (name, dims, axes, scaling, unit) | from the A2L (`core/maps/a2l_catalog.py`) |

After editing the A2L, re-derive the projections so nothing drifts:

```bash
python3 core/maps/a2l_to_symbols.py ecus/simos85/maps/simos85.a2l --out ecus/simos85/maps/a2l_symbols.csv
python3 core/maps/a2l_catalog.py    ecus/simos85/maps/simos85.a2l --out ecus/simos85/maps/a2l_catalog.csv \
    [--bin firmware/8R0907551F_Original.bin]   # optional: verify axis breakpoints are monotonic
```

Objects that are not pinned to a flash address (a RAM mirror, or a cal reached only through a runtime
pointer) cannot live in the A2L; they are documented in `maps/edit_targets.md` and the flow docs instead.

## Reproduce the labeled project

**No decompiled C is committed** — it is a derived work of the copyrighted firmware. Everything needed to
regenerate the exact analysis state IS committed (addresses, names, comments, pipeline scripts). One
command rebuilds the project and the decompiles:

```bash
source .env.sh                       # JAVA_HOME, GHIDRA_HOME (Ghidra 12.1.2 / JDK 21)
# supply firmware/8R0907551F_Original.bin locally (gitignored)
ecus/simos85/reproduce.sh
```

`reproduce.sh` is a two-line wrapper: it sources `ecu.conf` (load base, base registers, cal window, code
ranges, A2L, map-trace output) and runs the shared driver `core/pipeline/reproduce.sh`. The pipeline:
import+analyze → **FindBaseRegs/SetBaseRegs** → **CreateFunctions** (recreates every entry point
including the table-dispatched CAN/Com handlers auto-analysis cannot reach) → **ClaimOrphanCode** →
**ApplySymbols** + A2L cal labels → **MarkCalData** → **DecompileAll** (regenerates
`analysis/decompiles_r/`, gitignored) → disasm fallback → **ResolveCalReads** → **TraceMapCalls** →
**CoverageStat** (byte-level coverage → `analysis/coverage.log`). To verify the image first, set
`EXPECT_SHA` in `ecu.conf`.

Code coverage is effectively complete: nothing in the image linear-decodes as function-calling code
outside a defined function, and the residual undefined bytes are genuine cal data plus inter-bank
padding.

Canonical version-controlled inputs (RE metadata, not firmware code):

| file | holds |
|---|---|
| `ecu.conf` | this ECU's pipeline parameters (load base, base regs, cal window, …) |
| `analysis/function_entries.txt` | every function entry vaddr (one hex addr per line) |
| `analysis/symbols_merged.csv` | function/data names + comments (`addr,name,type,comment,source`) |
| `maps/simos85.a2l` | cal maps/curves/constants + provenance (canonical ASAP2) |
| `core/ghidra/*.java`, `core/pipeline/reproduce.sh` | the shared pipeline |
| `maps/edit_targets.md` | findings/addresses not represented as A2L objects |

> **Symbol provenance:** `symbols_merged.csv` contains only names confirmed against the code or the
> Funktionsrahmen (`source` ∈ {`verified`, `re-trace`, `fr-trace`}). Machine-proposed `llm` names were
> audited (20% actively wrong) and removed — see `analysis/symbol_name_audit.md`. Don't reintroduce
> unverified guesses.

## Open items

- What SBOOT checks when CBOOT hands it a block (`0x8001401c`), and the limit of the erase counter
  (`analysis/flash_protocol.md`).
- `flash/flash_simos85.py` uses a payload encoding that CBOOT rejects.
- How the ESP reacts when the engine keeps ACC active below 15 km/h (`maps/low_speed_floors.md`).
- Conditions of diagnoses 290 and 291, and the unidentified stored-fault inputs (`maps/acc_flow.md` §10).
- Remaining map catalog from the WinOLS `.ols` and the Funktionsrahmen into the A2L.
- A bench read of SBOOT.
