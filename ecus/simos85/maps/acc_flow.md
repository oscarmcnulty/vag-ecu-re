# ACC longitudinal path: CAN ingress → cruise state machine → torque and brake request

How the engine ECU turns the ACC request into engine torque and into the brake request it sends to the
ESP. Two topics have their own file: the ±limits on the ACC_01 command (`decel_limit_flow.md`) and the
behaviour below 15 km/h (`low_speed_floors.md`). Cal addresses are collected in `edit_targets.md`.

Load base `0x80000000`; `0xa00xxxxx` is the uncached mirror of `0x800xxxxx`; file offset =
`addr & 0x1FFFFFFF`. Names are those in `../analysis/symbols_merged.csv`. Statements are read from the
decompiled code or the image unless marked **inferred** or **open**.
`../ghidra_scripts/EmuAccPath.java` executes the whole chain below on the real code.

## 1. The chain

| step | function | does | output |
|---|---|---|---|
| receive | `801383e8` | decodes ACC_01, checks XOR and counter | `d0007bac` accel, `b057` ACC_Status |
| receive | `80106db8` | decodes ESP_05 | `esp05_*` |
| 1 | `80141904` | vehicle model: speed, measured accel, mass, road load | `7ce8`, `7cec`, `7cf8`, `7cfc/7cfe` |
| 2 | `80141248` | ACC_Status → internal request; gearbox type; drive ratio | `b29d`, `a5a9`, `a5a7`, `b29c`, `7cd0/7cd2` |
| 3 | `8013a754` | engine drag torque; basic-cruise (GRA) main state | `7c74`, `7c6e`, `b286` |
| 4 | `801408bc` | request conditioning, ESP permission, fault collection | `7cc6`, `b296`, `b298`, `b299`, `a5a2`, `a59c` |
| 5 | `8013c5d4` | limits, jerk limit, accel → drive torque, brake request | `7c8e`, `7ca4` torque, `7c9a` brake |
| 6 | `8013ef46` + `8013e8aa` | cruise state machine | `b28e`, `b28d`, `7caa` torque, `7cae` brake, `a58c` |
| 7 | `801411a4`, `80141528` | torque request output | `7ce0`, `a5ac` |
| 8 | `8014614c` | cruise diagnoses (§7), result used by step 4 in the next cycle | `aab5…aac5` |
| send | `80137a00` | TSK_02 to the ESP | CAN 0x10C |

`8014e91e` calls steps 4, 5 and 8 in that order. `d0007bac` has exactly two readers, `801408bc` and
`8013c5d4`. All addresses without a prefix are `d000xxxx`.

**Which frames are used is fixed in cal, not coding.** `0x80043bc6 = 0x0900` selects ACC_01 and disables
ACC_05; `0x80043caf = 0x06` (bit 0 clear → `a5a8 = 0`) selects the TSK_02 packer and the hold relay.

**The `801dxxxx–801exxxx` cluster is engine start/stop, not ACC** (`80102f60`, `801dfe06`, `801dec08`,
`801eca44`, `801e9b86`, `801df1e4`, `801031bc`). Its 13 inputs are the `*_StartStopp_Info` fields of the
other ECUs and its output is Motor_02 (0x081) `MO_StartStopp_Status`. The 15 km/h and 3 km/h thresholds in
that code (`0x800794ef`, `0x800794f2`, `0x8007a26a`, `0x80079536`) belong to start/stop.

## 2. Encodings

| domain | encoding | 0 | −3.0 m/s² |
|---|---|---|---|
| ACC_01 `ACC_Sollbeschleunigung` | 11 bit, 0.005 m/s², offset −7.22; `0x7ff` = invalid | `0x5a4` | `0x34c` |
| internal acceleration | u16 **offset-binary**, 850e-6 m/s² per count | `0x8000` | `0x7237` |
| TSK_02 `TSK_Verzoeg_Anf` | u8, 0.024 m/s², offset −3.984 | `0xa6` | `0x29` |
| speed | u16, 0.01 km/h (`5618`, `7ce8`) | | |

`800a4bbc` (`max_u16`, auto-named `min` by Ghidra) returns the **larger** value; in offset-binary that is
the weaker braking.

## 3. Received frames

Each decoder is driven by the poll loop `80108cc4` through an internal mailbox handle. The frame identity
follows from the XOR seed the decoder checks (`can_signal_map.md`) plus the bit layout.

**ACC_01 (0x109), handle 0x240, `801383e8`:**

| field | variable | used for |
|---|---|---|
| byte 3 + byte 4 bits 0-2 `ACC_Sollbeschleunigung` | `7bac` | the acceleration command, positive and negative |
| byte 2 bits 0-5 `ACC_zul_Regelabw_unten` | `b3e3` → `7cc2` | permitted deviation, lower; also relayed on TSK_04 |
| byte 4 bits 3-7 `ACC_zul_Regelabw_oben` | `b3e4` → `7cc4` | permitted deviation, upper |
| byte 5, byte 6 `ACC_neg_`/`ACC_pos_Sollbeschl_Grad` | `b3e5`, `b3e6` | jerk limits in `8013c5d4` |
| byte 7 bit 1 `ACC_Anhalten` | `a7ae` | hold request, relayed on TSK_02 (§8) |
| byte 7 bits 2-3 `ACC_Dynamik` | `b06a` | selects one of four cals in `8013e47c`; all are 500, so no effect |
| byte 7 bits 4-6 `ACC_Status_ACC` | `b057` | 3 or 4 = ACC active; the value other functions test |
| byte 7 bit 7 `ACC_Minimale_Bremsung` | `a7af` → `a597` | forces at least minimum braking |

Byte 7 bit 0 and byte 2 bits 6-7 are not decoded.

**ESP_05 (0x106), handle 0x600, `80106db8`:** brake pressure, `ESP_Fahrer_bremst`, `ESP_Verz_TSK_aktiv`,
`ESP_Konsistenz_TSK`, `ECD_Fehler`, `ECD_nicht_verfuegbar` and others. When the frame is missing,
`801aa558` sets `ECD_nicht_verfuegbar = 1`.

**ACC_05 (0x10D), handle 0x8a0, `801383fc`:** not enabled on this car.

**Checksum and counter are enforced, twice.**

1. The decoder accepts field values only when the XOR over all 8 bytes equals the seed. Three bad
   checksums in a row, or a counter that stays the same for four frames, replace the values with defaults
   (`801a61c0`) and clear the valid flag `a3c4`.
2. The torque monitor `8009cf94` recomputes the XOR from a raw copy of the frame (`b060…b067`) and checks
   the counter itself. A fault that persists for 12 cycles (`0x8004566c`) disarms the monitor (§6), which ends in
   status 3 if ACC torque is still requested.

A received `ESP_05` gets the same two checks (seed 7).

## 4. ESP permission (`801408bc`)

`b296` tells the later steps what the ESP allows:

| `b296` | meaning |
|---|---|
| 1 | driver brakes, or the brake inputs `a7bb`/`a7bd` are set |
| 0 | `ESP_Verz_TSK_aktiv = 0`, or ECD unavailable for two cycles |
| 2 | ESP is braking for TSK and ECD is available |

`0x80043cd0 = 1` selects `ECD_nicht_verfuegbar` as the ECD input (0 would select `ECD_Fehler`).
The debounced flag is bit 0 of `b299`. `0x80043297 = 0x01` passes it on as `a5a2`, which makes the state
machine leave the active state (§5). The other `b299` bits record disagreement between what the engine
asks and what the ESP reports (§7).

## 5. Cruise state machine (`8013ef46`, `8013e8aa`)

`STATE_CRU_CTL` is `b28e`; the copy sent on CAN is `b28d`.

| state | meaning | CAN status | torque `7caa` | brake `7cae` |
|---|---|---|---|---|
| 0 | standby | 0 | off | off |
| 1 | regulating, torque and brake (`8013e47c`) | 1 | active | active |
| 2 | driver overrides with the accelerator (`8013e674`) | 2 | ramp | ramp |
| 3 | fault | 3 | off | off |
| 4 | special standby when `b298 = 4` | 0 | off | off |
| 5 | regulating, brake only (`8013e3f8`) | 1 | parked | active |
| 6 | one-cycle transition from 1 or 2 to 0 | 0 | ramp | ramp |

Each cycle `8013ef46` builds three words:

- **Permission** `d000115f`: `b297 = 1`, `a594`, `a55d`/`a5a5`, `a587`; must equal `0x80043421 = 0x1B`.
- **Inhibit** `d0001169`, masked by `0x80043422 = 0xEF` into `d0001160`; must be 0:

| bit | condition |
|---|---|
| `0x01` | driver braking for 3 cycles (`0x8004377a`) |
| `0x02` | `b298 = 0` |
| `0x04` | `a5a2`: ESP reports ECD unavailable |
| `0x08` | ESP speed signal invalid (`b1c7`) once the car has been faster than 10 km/h, or `a335` |
| `0x10` | gear condition; masked out by `0xEF` |
| `0x20` | torque monitor fault `a03b` |
| `0x40` | a required diagnosis has not run (`80086b60`) |
| `0x80` | clutch/gear condition; manual gearbox only |

- **Secondary** `b291`: non-zero moves 1 → 5. Bit 3 is "engine warm-up not finished" (`9f57 = 0`).

Transitions:

- 0 → 1 needs permission, no inhibit, no secondary condition and no driver braking. **Speed is not a
  condition.**
- 1 or 2, permission lost or inhibited → 6 → 0 over two cycles.
- 1 → 5 on a secondary condition. 5 → 0 when permission is lost, an inhibit appears or
  the driver brakes.
- 1 ↔ 2 on accelerator pedal `7e84` (`0x800439f8` = 1004, `0x800439fa` = 973) and on the torque the pedal
  requests.
- any → 3, see §7. State 3 has no exit in `8013e8aa` (`8013e8c2` jumps to the end); only the module reset
  `801abc7c` clears it.

No transition compares vehicle speed. The two speed terms in the machine only set sub-flags: `118a`
(cleared above 10 km/h, part of inhibit bit `0x08`) and a creep flag below 3 km/h (`0x80043c78`).

`a5ac` = "ACC torque valid" = state ∈ {1, 2, 5, 6} (`80141528`).

## 6. Torque output

`7ce0` (`acc_engine_torque_request`) is read by `8009c0b4`, `800a0c9c`, `8011b414`, `8014e91e`, `8014f794`,
`801647c0`, `80141904` and `8013689c`. `8011b414` takes the larger of driver and ACC torque while `a5ac` is
set. None of them compares vehicle speed.

**Torque monitor (EGAS level 2), `8009c0b4`.** ACC torque is permitted while `ACC_Status_ACC` is 3 or 4 and
the inputs are valid (`a03f = 0`). When the permission ends, a counter runs out (6 to 24 cycles,
`0x800456c0…c5`) and the permitted torque becomes 0; ACC torque still requested 12 cycles later
(`0x8004566d`) sets `a040` → `a03b` → status 3. Driver braking or an invalid ESP_05 also withdraws the
permission (`a02e`). The monitor reads no vehicle speed. The A2L names `C_VS_MIN_CRU_MON` for
`0x800456c0/bd` were wrong; these are cycle counts.

## 7. Status 3: the fault state

`b28d = 3` (`Fehler_GRA_ACC`) is sent on both TSK_02 (`TSK_Status_GRA_ACC_01`) and TSK_04
(`TSK_Status_GRA_ACC_02`); both packers read the same byte. Three routes lead to it:

| route | condition | from state |
|---|---|---|
| A | `a59c ≠ 0` or `b298 = 3` | any |
| B | driver brakes for 20 cycles (`0x8004377c`) while ACC still reports "active" (`b297 = 1`) | 0 |
| C | neither GRA nor ACC coded, with `aab5` set (`0x80043d7f = 1`) | reset branch |

`a59c` is set by any bit of the fault word `c000118a` (mask `0x80043cf2 = 0xFFFF`) or of `d00016e9`
(mask `0x80043296 = 0xFF`):

| fault word bit | source |
|---|---|
| `0x0001`, `0x0002` | `a68a`; `a690`, `a691` (`8010ce2c`) |
| `0x0004` | diagnosis 277 |
| `0x0008`, `0x0010` | LS_01 (lever) missing or invalid |
| `0x0020` | diagnoses 281, **286, 287** |
| `0x0040` | torque monitor `a03b` (§6) |
| `0x0080`, `0x0100`, `0x0400`, `0x0800`, `0x2000`, `0x4000` | `a9d7`, `aa2c`, `aa6f`, `a9ed`, `aa30`, `aa4e` (stored faults of other functions; not identified) |
| `0x0200` | `a9a5` plausibility (`80174730`) |
| `0x1000` | diagnoses 290, 291 |
| `0x8000` | `aa38`, `aa39`: ACC frame faults |

`d00016e9` contains diagnoses 278 (bit `0x40`) and 279 (bit `0x80`) and the ESP_05 / Getriebe validity
flags. `b298 = 3` comes from `aa38`/`aa40` or from the GRA fault latch `a551`.

**The cruise diagnoses, `8014614c`.** Each has a set and a heal debounce, in cycles. `0xFF` means "never",
so a set of `0xFF` disables the diagnosis and a heal of `0xFF` latches it until the module is reset.

| no. | input | meaning | set | heal | result |
|---|---|---|---|---|---|
| 277 | `a5a3`, `a5a0` | lever variant does not match the coding | 13 | never | fault |
| 278 | `a59f` | ESP disagrees with the brake request: `b299 & 0x84` | 30 | never | fault |
| 279 | `a59e` | ESP disagrees with the brake request: `b299 & 0x70` | 5 | never | fault |
| 280 | `a59d` | ACC_01 value invalid while ACC inactive | 1 | never | state 4 |
| 281 | `a57f` | measured deceleration beyond the limit by 1 m/s² | 100 | never | fault |
| 282, 283 | `a586`, `a589` | from the state machine | 1 | never | used in step 4 |
| 284, 285, 292 | `1239`, `a5a1` (ECD unavailable), `a54e` | | disabled | | |
| **286** | `a580` | **ACC_01 command below the lower limit** | **1** | **never** | **fault** |
| **287** | `a581` | **ACC_01 command above the upper limit** | **1** | **never** | **fault** |
| 288, 289 | `a5b1`, `a5b0` | vehicle-model signals | 288 disabled, 289: 25 | 1, 25 | not a fault |
| 290 | `a582` | deviation while the ESP brakes | 125 | never | fault |
| 291 | `a583` | deviation while the ESP does not brake | 125 | never | fault |

Diagnoses 286 and 287 are what latches ACC at −3.0 m/s² (`decel_limit_flow.md`). `b299` bits:
`0x01` ECD unavailable, `0x02` ESP brakes although never asked, **`0x04` engine asks for braking but
`ESP_Verz_TSK_aktiv = 0`**, `0x08` ESP still brakes after the request ended, `0x10` `ECD_Fehler`, `0x40`
`ESP_Konsistenz_TSK`, `0x20`/`0x80` other ESP faults while active. Diagnoses 290 and 291 trip when the car accelerates more than
1.5 m/s² (filtered; `0x8004302a`, `0x8004302e`) above the setpoint for 125 cycles: 290 while the ESP brakes for
TSK (`b296 = 2`), 291 otherwise and only while the engine delivers positive drive force. Braking harder than
requested trips neither.

## 8. Frames to the ESP

**TSK_02 (0x10C), `80137a00`, every 20 ms:**

| byte.bit | signal | source |
|---|---|---|
| 0; 1.0-3 | checksum (seed 0x0D), counter | |
| 1.4 | `TSK_Anhalten` | `a58d` |
| 2.0-1 | `TSK_Status_GRA_ACC_01` | `b28d` |
| 2.2-7 | `TSK_Fahrzeugmasse` | `7b70` |
| 6.5 | `TSK_Codierung_ACC` | `a79f` |
| 6.6 | `TSK_Zwangszusch_ESP` | `b28f` ∈ {1, 2} |
| 6.7 | `TSK_Freig_Verzoeg_Anf` (brake enable) | `a58c` |
| 7 | `TSK_Verzoeg_Anf` | `7cb8`, clamped to [−3.984, +2.112] |

The brake enable `a58c` is set in states 1 and 5 when the request goes below what engine drag delivers. In
the emulation −0.1 m/s² leaves it off and −0.2 m/s² sets it. `7cb8` follows `7cae` only while `a58c` is
set. `a58c` does not depend on ECD: if ECD is unavailable and the state machine is kept active, the engine
still asks for braking, and diagnosis 278 latches status 3 (`low_speed_floors.md`).

How `a58c` is formed [code]: `8013c5d4` subtracts engine drag from the torque demand `7c98`; the rest is `7c90`. When it falls below the
curve `7ca6` (`0x80061000`, -40 to -75 over speed; released about 47 counts higher), flag `11d3` clears and `7ca2` passes the rest on, limited to at
most -3. `8013e3f8` follows it with a rate limit into `c000113c`, and `a58c` is set at `c000113c` <= -3 (`0x80043a7a`). The deceleration
request itself plays no part, and `7cb8` is not sent before.

**This delays the start of braking above 15 km/h** [car, route 000003f8, 13 brake starts]; what it costs in distance is in §9. The ESP is asked only once the torque demand has run down to
overrun, at a request of -0.36 to -0.90 m/s² and 0.8 to over 5 s after it crossed zero. Net torque follows the demand (Motor_01) with a lag of 0.32-0.36 s
in gears 2-4, so at that moment the engine often does not deliver the drag yet. Worst case 194.2 s: request -0.90, measured -0.1 m/s²,
demand -25 Nm, actual torque -2 Nm net. `TSK_ax_Getriebe` follows ACC_01 without visible lag, so the setpoint is not what is late.

**The loop behind it** [code, emu]. `7c98` = feed-forward (`c00010c0`: mass × jerk-limited request + road load) + P (`c00010d4`/4) + I (`c00010a4`/64), one
unit being about 2 Nm at the wheels. It is almost pure feed-forward: 1 m/s² of error gives only about 25 units of P against about 390 units of
feed-forward per m/s² requested. The measured deceleration therefore hardly brings the brake forward, and the lagging engine torque is not an input.

`EmuAccPath.java replay` runs the chain on logged speed, rpm, request, drag and ESP signals, with I set once from the logged demand 3 s before the
brake start. The enable then comes within 0.16 s of the car in 9 of 13 starts (takeover: 194.14 s, car 194.16 s). Of the other four, one
is 0.5 s late, two do not trigger within 0.5 s after the car, and one cannot be seeded because the demand was already at its floor. Payload is assumed (400 kg; 0 or 600 kg
shifts the takeover by +0.34/-0.20 s).

**Why the enable waits** [code, emu, car]. The enable needs `7c90` = `7c98` - credited engine drag to pass three checks in series: below the curve
`0x80061000`, at or below `0x80043a86` (0) and at or below `0x80043a7a` (-3). Raising the curve alone therefore gains only 0.08 s. The credit is the full
engine drag at that instant, but the delivered torque (`MO_Mom_m_ex`) follows the target like a filter of about 0.44 s: measured acceleration over 9
starts follows the delivered torque with 0.05 s shift and the target with 0.40 s. At the takeover call 0.55 m/s² was credited and about 0 delivered.
The code that filters the torque (`7700` follows `7a68`, `80115a12`/`80115340`) is read, not emulated.

Takeover, 0.90 s from the request crossing zero to the call: drag credit 0.46 s, stored I 0.34 s, road load 0.10 s (removed in that order, calculated
from the matching replay).

The credit is limited by curve `0x8006192c` (5 points over speed, stock -5000 = no limit; read only by `8013c5d4`). Replayed with the curve at 0 the call
comes 0.40, 0.44 and 0.42 s earlier (starts at 194.2, 349.3 and 531.9 s), once, without dropping out. The engine torque still runs down to full drag, now together with the
brake. Expected side effect: the brake is also requested in gentle slowing that engine drag alone would cover. Not driven.

Takeover variants with stock cal and the logged car motion kept: request 0.6 m/s² stronger from the zero crossing 0.52 s earlier, 0.35 s lead on a
falling request 0.40 s earlier.

**End of a brake phase** [code, car]. While the ESP brakes for TSK (`b296 = 2`) and reports `ESP_Status_Bremsdruck`, the torque demand is capped at `c0001112` =
drag + `7c9c`, exactly the release threshold of the enable. The enable therefore cannot end before the pressure is gone: in 9 of 9 cases in 6 drives it ended one
20 ms frame after the flag. The cap also draws down the integrator, so drive torque returns slowly after braking.

**TSK_04 (0x10E), `80137d0c`:** status (`b28d`), `TSK_zul_Regelabw` (`7cc2`), `TSK_ax_Getriebe` (`7c92`),
`TSK_Wunsch_Uebersetz` (`7d06`).

**Hold relay.** `TSK_Anhalten` copies `ACC_01.ACC_Anhalten` while the state is 1 or 5 and the car is ACC
coded (`8013ef46:944`). It has no time limit in the engine and drops when ACC_01 is lost. The engine sends
no parking-brake request on any path. How the ESP executes the request is in
`../../esp8/8R0907379BG/docs/decel_paths.md`.

**Stop-and-go variants.** The formal follow-to-stop mode is not compiled in: its limit curve `0x8005b734`
is all zero and coding it (cell 27 = 3) ends in status 3. The ACC_05 variant (drive-off through
`80141528`, hold logic in `8010a6ec`) exists in the code but is disabled by `0x80043bc6`/`0x80043caf`;
enabling it switches the TSK_02 hold relay off.

## 9. The whole loop as a model: request to vehicle speed

`../model/long_model.py` closes the loop: it gets the state at one moment and the ACC_01 request, and computes speed from there without further log data.
Parameters are in `../model/params.json`; `../model/extract.py` prepares the logs. Tested on 10 drives, each predicted with parameters fitted on
other drives, up to 52 km/h and down to standstill. The structure was developed while looking at the same drives, so a new drive is the final test.
Phases in which the ESP has already released the brake (hold limit, `decel_paths.md` §6 of the ESP) are left out.

| ahead | rms | median | 90 % within | rms if the car followed the request exactly |
|---|---|---|---|---|
| 2 s | 0.70 km/h | 0.37 | 1.11 | 1.35 |
| 5 s | 1.15 km/h | 0.59 | 1.76 | 2.33 |
| 8 s | 1.27 km/h | 0.61 | 2.21 | 2.89 |

| stage | law | source |
|---|---|---|
| setpoint | request after 60 ms | car |
| measured acceleration | speed difference over 0.2 s, then 0.3 s filter: about 0.4 s old | emu |
| controller | demand = 0.174 x mass x setpoint + 39 + 24 x error + integral of 190 x error per s (units of about 2 Nm at the wheels, error in m/s²). Slope is **not** fed forward (`0x80043dd6` = 1 selects `7cfc`), the integrator has to learn it | code, emu |
| brake enable | §8 | code, emu, car |
| engine | first-order, about 0.3 s plus 0.08 s | car |
| gearbox | down 5-4 at 33, 4-3 at 25, 3-2 at 17 km/h; the ratio changes about 1 s after `GE_Zielgang`; converter open mostly in 1st and 2nd | car |
| driveline, road | 0.63 of the engine force arrives when driving, 1.08 on overrun; 0.16 m/s² rolling | car |
| brake above 20 km/h (TSK_02) | about 0.3 s without effect, then integral only, with a dead band when it brakes too little (model 0.1 m/s², ESP code 0.22; the exact ESP law gives the same score, 1.28 km/h at 8 s) | ESP code (emu), car |
| brake below 20 km/h (EPB_01) | the relay starts it at 20 km/h on a negative request and ends it at zero; direct feed-forward, gain about 0.9; grows by at most about 0.5 m/s³ (slow pump map, fitted 0.4-0.7) | ESP code (emu), car |

**What matters for speed.** Removing the integrator from the model raises the 8 s error several times over; engine lag and brake build-up come next. The engine
drag credit (§8) moves the brake call but hardly changes speed.

**Takeover at 198 s, model with parameters from the other drives.** The car went 9.1 m further from 190.2 to 198.0 s than exact tracking of the request. Made ideal
one at a time, the stages save: ESP brake build-up on TSK_02 2.3 m, engine lag 1.4 m, drag credit 0.6 m, handover at 20 km/h 0.4 m; all together 4.5 m. The
rest is not split up: the controller itself and model error. The model ends at 5.1 km/h, the car at 8.6 km/h; it underestimates the braking shortfall and
the handover dip at strong requests.

**Not covered.** Slope changes during the prediction, bumps, the 2-3 upshift point (22-34 km/h, varies), and driving above 52 km/h.

## 10. Open

- Identity of the stored-fault inputs `a9d7`, `aa2c`, `aa6f`, `a9ed`, `aa30`, `aa4e`.
- Exact conditions of diagnoses 290 and 291.
- Brake-light and voltage inputs `a7bb`, `a7bd` and `b7f0` (used by the monitor) are not traced to a pin.
