# What the Stage 1 and Stage 2 files change

Three-way comparison of `8R0907551F_{Original,Stage1,Stage2}.bin`, with every changed block traced to the code
that reads it. Stage 1 differs from stock in 3405 bytes, Stage 2 in 3601. **All changes are in the calibration
(`0x40940`–`0x7a393`); no code byte differs.** Flash address `0x800xxxxx` = file offset `addr & 0x1FFFFFFF`.

Neither file has a corrected checksum: both still hold the stock CRC at `0x80040304`
(`../analysis/RE_findings_checksum.md`). The WinOLS project labels them "NOCS".

Neither file touches the addresses of the low-speed ACC edits (`low_speed_floors.md`), the ACC state machine or
the ACC limits.

## Summary

| | Stock | Stage 1 | Stage 2 |
|---|---|---|---|
| Torque ceiling at the clutch, peak (automatic) | 433 Nm | 600 or 658 Nm by variant | 520 Nm |
| Torque ceiling at 6000 rpm | 330–359 Nm | 600 or 648 Nm | 520 Nm |
| Load limit, peak | 960 mg/stroke | 1202 | 1150 |
| Manifold pressure limit (absolute) | 2000 hPa | 2096–2251 | 2400 |
| Pressure ratio limit, peak | 2.50 | 2.63 | 2.63 |
| Base ignition at high load, ≥ 2000 rpm | – | +1.1…1.9° | +1.5…1.9° |
| Lambda at full load | 0.95 → 0.90 | 0.90 → 0.80 | 0.90 → 0.80 |
| Fuel rail pressure, peak | 115 bar | 129 | 129 |
| Rev limit | 6500–7200 rpm | 7392 | 7392 |
| Speed limiter | 203 km/h | 300 | 320 |
| Exhaust temperature thresholds | 841–1000 °C | 900–1030 | 900–1030 |
| Air-path diagnoses | on | on | 9 switched off |
| P0420 / P0430 (catalyst) | on | on | fault records erased |

Stage 1 raises the torque limits further and leaves the diagnoses alone. Stage 2 has lower torque ceilings, a
higher boost limit, and removes the diagnoses that would react to a changed air path or missing catalysts.
That fits a car with modified hardware, but the files do not say which hardware.
The EGAS level-2 torque monitor (faults 368–377, `mon`, `tqi_mon`, …) is not changed in either file.

## Torque

| address | object | read by | change |
|---|---|---|---|
| `0x560f4` + variant·`0x1e0` + gearbox·`0xf0`, 4 maps, 12 rpm × 10 gears | permanent torque ceiling, automatic | `800fed30` | S1 variant 0: 380 (1000 rpm) → 600 Nm; variant 1: 380 → 658. S2: 348 → 520, 500 at 7000 rpm |
| `0x56554`, `0x56644`, same axes | ceiling in efficiency mode | `800fe9fc` | 177–325 Nm → S1 600, S2 520 everywhere, so efficiency mode no longer limits |
| `0x55e64` | last two rows of the 6 × 8 factor map `0x55e24` over rpm | `800fed30` | 0.60–0.77 → 1.0. The factor multiplies the ceiling |
| `0x57bd4` 16 × 12 | `ip_tqi_ref`, indicated torque over load and rpm | `8015012c` | only the two highest load columns: +3 % and +3…6 % |
| `0x568b4` | ceiling while any of a set of fault flags is set (flags not identified) | `800fed30` | S1 378–406 → 629 Nm; S2 stock |
| `0x55f04` | share of the maximum torque from which a cruise request counts as full load | `801647c0` | S1 0.975 → 1.0, S2 stock |

The variant comes from `b3cb` (coded variant, 0 or 1); it was not determined which one this car uses.
A conventional automatic uses gearbox index 0.

Without effect on this car:

- `0x56764`, `0x5680c` (12 × 7) and `0x564c4`, `0x5650c` (6 × 6) are read only for a manual gearbox (`a736` = 0).
- `0x568c4`, `0x5696c` (12 × 7) are a second, higher ceiling that is blended in with weight `0xc0000e94`.
  The enable mask `0x8004241e` is 0 in all three files, so the weight is 0 when the engine runs.
- In Stage 1, `0x5680c`, `0x568c4` and `0x5696c` are shifted against the map grid. `0x5680c` has 612 Nm in the
  1000 rpm row and `0x5696c` 629 Nm. It looks like a misplaced paste. It would matter on a manual car.

## Air and boost

Pressure scale 0.0829175 hPa, pressure ratio 1/4096, load 0.0211948 mg/stroke, blower speed in rpm. The stock
values land on round numbers in these units.

| address | object | read by | change |
|---|---|---|---|
| `0x48dde` | maximum load over rpm; limits the load setpoint above 2500 rpm (`0x80040aec`) | `8014fe88` → `7580` → `800faef8` | S1 +6…32 %, S2 +5…21 % |
| `0x48e2c` | maximum manifold pressure, 2000–7000 rpm | `800faef8` | 2000 hPa → S1 2096–2251, S2 2400 |
| `0x49114` 8 × 6 | maximum pressure ratio over rpm and temperature | `800faef8` | +5 % and more towards high rpm and temperature; both |
| `0x48bec` 12 × 12 | supercharger flow over pressure ratio and blower speed (0–18000 rpm) | `800faef8`, `800bc788` | raised above 10000 rpm; S1 up to +41 %, S2 up to +28 % |
| `0x48e38` | upper pressure bound for running a load diagnosis | `8013273c` | 3000 → 3300 hPa |
| `0x49174` 6 × 6 | expected pressure ratio, reference of diagnoses 431/432 | `8013273c` | 1.42–2.10 → 1.85–2.52 |
| `0x4925c` | load curve for an alternative calculation | `8014fe88` | +30 %, **no effect**: `0x80040be4` = 0 selects the other path |

## Mixture and fuel pressure

| address | object | read by | change |
|---|---|---|---|
| `0x57620` 8 × 12 | lambda (1/1024) at full load over time and rpm | `8014e668` → `7af8` → `8011a6ac` (upper limit of the lambda setpoint) | 0.95 → 0.90 becomes 0.90 → 0.80; both |
| `0x5774e` | upper half of `0x57734`, lambda after 200 cycles of a second condition | `80164930` | 0.90 → 0.87; both |
| `0x5ee5c` 12 × 10 | `ip_fup_sp_hom`, rail pressure | `800c205c` | only the two or three highest load columns from 4500 rpm: 110–115 → 114–129 bar; both |
| `0x6d354` 10 × 12 | reference lambda of the exhaust temperature model | `80119728`, `80118c48` | S2 mostly richer at high load. It changes the modelled temperature, it is not the mixture setpoint |

## Ignition

Angles 0.375° per count, offset −35.625° (absolute) or −48° (corrections).

| address | object | read by | change |
|---|---|---|---|
| `0x531c0`, `0x53280`, 12 loads × 16 rpm | base ignition, two banks | `800fe060` | five highest load rows, 2000 rpm upwards: +1.5…1.9°; Stage 1 has +1.1…1.9° in the first bank |
| `0x7861c`, `0x786dc`, `0x7879c`, 16 rpm × 12 loads | second set of ignition maps, interpolated by an operating-mode value | `8011d2b4` | +0.4° from about 1500 rpm, +1.5° at high load, single cells up to +3°; both |
| `0x74084` 16 rpm × 6 temperatures | temperature correction of the ignition | `800cb8b8` | +0.75° in every cell; both |

The load axis of the two base maps (`0x528c0`) ends at 700 mg/stroke, so above that the base timing no longer
retards with load. Both files add timing there while also raising the load.

## Which limit holds the stock car

Estimate from the maps, no full-throttle log yet. The torque ceiling, not the load limit: 330 Nm at 6000 rpm is 207 kW, and
`ip_tqi_ref` (load axis `0x56dd0`, to 1250 mg/stroke) gives about 535 Nm indicated at the 907 mg/stroke allowed there. Raising
the ceiling `0x560f4` alone therefore adds torque until the stock load limit or the 2000 hPa pressure limit takes over.
Stage 1's 600 Nm ceiling is above what its own load limit allows, so load and pressure are its real limits.

## Rev and speed limits

| address | object | read by | change |
|---|---|---|---|
| `0x4449e`–`0x444ed` | rev limit per gear (×32 rpm) | `8017a1e0` | 6496–7200 → 7392 |
| `0x44505`–`0x4451b` | rev limit over temperatures and other conditions, including fallback values of 3296, 4960 and 6816 rpm | `8017a1e0` | all → 7392 |
| `0x444ee`, `0x444f2` | limit in a special condition, 2 of 5 cells | `8017a1e0` | 4352 → 5664 (both); 4896 → 5344 (S2) |
| `0x43c2c` × 4 | speed limiter (0.01 km/h). The fifth value, 80 km/h, is unchanged | `800dd3a4`, `8017338c` | 203 → 300 / 320 |
| `0x43c3a`, `0x43c3c` | upper bound of a cruise speed (`7c60`) | `8013a754` | 210 / 209.2 → 300 / 320 |

## Exhaust temperature

Scale 1/16 K, stored either in kelvin or (`0x423ce`) in °C.

| address | read by | stock → tuned |
|---|---|---|
| `0x4119e` | `801564d0` | 990 → 1030 °C |
| `0x411ac`, `0x411bc` | `800e5f8c` | 1000 → 1030 (upper end of a diagnosis window) |
| `0x411b0`, `0x411b2` | `80158f3e` | 841 → 900 |
| `0x449fc`, `0x44a08` | `8018e814` | 875 → 900; S2 `0x44a08` 925 |
| `0x44a18`–`0x44a1e` | `8017d50c` | 950 / 970 → 1000 |
| `0x423ce` | `800ffba8` | S2 850 → 900 (a function is inhibited above it) |

Both files let the exhaust run hotter before the engine reacts.

## Diagnoses removed in Stage 2

Fault names come from the ordered name list at `0x8bb24` (name = entry id + 5), codes from the fault records
(`0x8008615c + 16·id` → record, first word = code). The two agree, e.g. 364 = `cat_diag_1` = P0420.

`0x40956 + n` holds the debounce increment of a diagnosis, `0x4096e + n` its limit. Increment 0 means the fault is
never set. Stage 2 clears the increments up to `0x40969`; nine of them were active:

| id | name | code |
|---|---|---|
| 415 | `amp` ambient pressure sensor | P0606 |
| 439 | `amp_orng` ambient pressure range | P0606 |
| 431 | `load_map_ctl_max` manifold pressure deviates from the model | P0235 |
| 434 | `load_pdt_ctl_min` | P2279 (intake leak) |
| 423, 424, 425, 426, 438 | `load_tps_*` load does not match the throttle | P0068 |

The electrical diagnoses of the manifold pressure sensors (416, 417) and `pdt` (418) stay on.

| address | effect |
|---|---|
| `0x40940` | upper limit curve of diagnosis 431: pressure ratio deviation 0.25–0.35 → 8, unreachable |
| `0x40abc` | tolerance between pressure signals in diagnosis 442 `map_plaus` (P0236): 125 → 200 hPa |
| `0x4eb6c`, `0x4eb78` | load window (450–550 / 80–200 mg/stroke) of an exhaust diagnosis enable, `8012df54` → `a11f`, used by the downstream lambda sensor diagnoses in `800e4aac`. Now empty, so they never run |
| `0x6567a`–`0x6571f` | fault records set to zero: 364 and 365 (**P0420, P0430**) |

The last block starts and ends in the middle of the list and also erases the records of CAN faults 153 (U0002),
172 (U1004) and 189 (U0164), and the end of the record of 155 (U0402/U0101, gearbox). Reporting of those faults is
damaged as a side effect.

## Not resolved

- `0x7a38c`: part of an 8-point curve at `0x7a38b` over `0x7a306`, read by `801ea284` in the start/stop code. Both
  files raise it (peak 88 → 108). Meaning unknown; not ACC.
- Which quantity selects between the three maps at `0x7861c`.
- Which code raises 364 and 365.

## Origin of the files

The three images sit back to back from file offset `0x4ee9f` in the WinOLS project `8R0907551F.ols`, in the order
**Original, Stage 2, Stage 1**. The firmware-derived images stay out of the repository.
