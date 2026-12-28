# ACC calibration reference (8R0907551F)

Every cal address the ACC work has identified, with its stock value and what it does. This is a reference,
not a change plan. Flash address `0x800xxxxx` = file offset `addr & 0x1FFFFFFF`.

**Any change to the cal needs the cal checksum corrected** (`../flash/prep_cal.py`,
`../analysis/flash_protocol.md`).

## Command range

| address | stock | meaning | doc |
|---|---|---|---|
| `0x8005b728`–`0x8005b730` | 5 × `0x7237` | lower limit, ACC coded, −3.000 m/s² (`raw = 0x8000 + a / 850e-6`) | `decel_limit_flow.md` |
| `0x8005b71c`–`0x8005b726` | 6 × `0x7237` | lower limit, GRA coded | |
| `0x8005b700`–`0x8005b70a` | 6 × `0x8931` | upper limit, +2.000 m/s² | |
| `0x80043068` | `0x8000` | margin of diagnosis 286 (command below lower limit) | |
| `0x80043066` | `0x8001` | margin of diagnosis 287 (command above upper limit) | |
| `0x800437a4` / `a5` | 1 / `0xFF` | diagnosis 286 set / heal debounce | |
| `0x800437a2` / `a3` | 1 / `0xFF` | diagnosis 287 set / heal debounce | |
| `0x6db1` in `80137a00` | code | fixed lower limit of `TSK_Verzoeg_Anf`, −3.984 | |

The diagnoses compare against the same curves, so moving a curve moves the fault threshold with it.

## Reaction to the ESP withdrawing ECD (below 15 km/h)

| address | stock | meaning | doc |
|---|---|---|---|
| `0x80043422` | `0xEF` | inhibit mask of the state machine; bit `0x04` = ECD unavailable → standby; `0xEB` keeps ACC active below 15 km/h | `low_speed_floors.md` |
| `0x80043297` | `0x01` | which `b299` bits form `a5a2`; bit 0 = ECD unavailable | |
| `0x80043cd0` | `0x01` | ECD input: 1 = `ECD_nicht_verfuegbar`, 0 = `ECD_Fehler` | |
| `0x80043295` | `0x84` | which `b299` bits feed diagnosis 278; bit `0x04` = ESP does not brake although asked | |
| `0x800437b2` / `b3` | 30 / `0xFF` | diagnosis 278 set / heal debounce | |
| `0x80043294` | `0x70` | which `b299` bits feed diagnosis 279 | |
| `0x800437ae` / `af` | 5 / `0xFF` | diagnosis 279 set / heal debounce | |
| `0x80061000` | 5 × u16, -40 … -75 | force threshold for asking the ESP to brake, over speed (axis `0x8005a504`) | |

The 15 km/h threshold itself is in the ESP.

## State machine and faults

| address | stock | meaning |
|---|---|---|
| `0x80043421` | `0x1B` | permission bits that must all be set |
| `0x80043423` | `0xFF` | mask of the secondary conditions (state 1 → 5) |
| `0x8004377a` | 3 | cycles of driver braking until standby |
| `0x8004377c` | 20 | cycles of driver braking with ACC still "active" until status 3 |
| `0x800439f8`, `0x800439fa` | 1004, 973 | accelerator pedal thresholds, state 1 ↔ 2 |
| `0x80043c78` | 300 | creep sub-flag, 3 km/h |
| `0x80043cf2` | `0xFFFF` | fault word mask |
| `0x80043296` | `0xFF` | second fault word mask |
| `0x80043298` | `0xFB` | selector mask for `b298` |
| `0x80043d7f` | `0x01` | status 3 on wrong coding |
| `0x80043a96`, `0x80043aa2`, `0x80043aa4` | 500 | the four `ACC_Dynamik` factors, all equal |
| `0x80043650`, `0x80043652` | 20, 10 | torque slope limits, falling and rising |

A set debounce of `0xFF` disables a cruise diagnosis. The full list of diagnoses is in `acc_flow.md` §7.

## Torque monitor (level 2)

| address | stock | meaning |
|---|---|---|
| `0x800456c0`, `bd`, `c3`, `c4`, `c5` | 15, 15, 13, 6, 24 | cycles until the torque permission runs out |
| `0x8004566d`, `0x8004566c` | 12, 12 | debounce: torque fault, ACC_01 checksum/counter fault |
| `0x800456eb` | 1 | monitored frame: 1 = ACC_01, 0 = ACC_05 |
| `0x800455a6` | −4130 | brake request check at −3.50 m/s², GRA coding only |

## Frame selection

| address | stock | meaning |
|---|---|---|
| `0x80043bc6` | `0x0900` | ACC_01 used, ACC_05 off |
| `0x80043caf` | `0x06` | bit 0 clear: TSK_02 with hold relay |

## Performance and tuning

See `performance_maps.md` and `tune_diff_analysis.md`; the machine-readable store is `simos85.a2l`.
