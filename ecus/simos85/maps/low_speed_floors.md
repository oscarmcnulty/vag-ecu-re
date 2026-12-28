# ACC below 15 km/h

**The engine has no speed limit of its own on ACC.** Acceleration and deceleration both stop at about
15 km/h because the ESP reports `ECD_nicht_verfuegbar` (externally controlled deceleration unavailable) and
the engine answers by switching ACC to standby. The threshold is in the ESP; the reaction is in the engine
and is set by calibration.

Names and the overall path are in `acc_flow.md`. How the ESP decides is in
`../../esp8/8R0907379BG/docs/decel_paths.md`.

## What happens

```
ESP_05 bit 33 ECD_nicht_verfuegbar
  → a4f2 → two-cycle debounce → b299 bit 0                 801408bc   (0x80043cd0 = 1 selects this bit)
      → b296 = 0                                           "ESP does not brake"
      → a5a2, through mask 0x80043297 = 0x01
           → inhibit word bit 0x04, mask 0x80043422 = 0xEF 8013ef46
                → state 1/5 → standby                      8013e8aa
                     → a5ac = 0 → engine drops ACC torque  80141528
```

On the car the flag is set in 100 % of samples below 15 km/h and in none above 16 km/h, and ACC drops out
about 50 ms after it. This is a normal change to standby (status 0), not a fault.

`a5a2` contains only the ECD flag; its two other terms are disabled in cal (`0x80043d2c`, `0x80043cae`).
Its only reader is the inhibit word.

## No other speed limit on the path

- The state machine has no speed condition for entering or leaving the active state (`acc_flow.md` §5).
- The limits on the ACC_01 command are flat over speed (`decel_limit_flow.md`).
- No reader of the torque request compares vehicle speed, and neither does the torque monitor `8009c0b4`
  (`acc_flow.md` §6).
- The 15 km/h and 3 km/h thresholds `0x800794ef`, `0x800794f2`, `0x8007a26a` and `0x80079536` belong to the
  start/stop function. The values 15 and 13 at `0x800456bd…c3` are cycle counts of the torque monitor.

## Emulation

`../ghidra_scripts/EmuAccPath.java` runs the complete chain on the real code: ACC engages at 30 km/h and is
then continued at the test speed. Request +1.0 m/s², raw torque request `7ce0` after 45 cycles of 20 ms:

| km/h | ECD available | ECD withdrawn, `0x80043422 = 0xEF` (stock) | ECD withdrawn, `0xEB` |
|---|---|---|---|
| 20 | 13731 | 0 (standby after 2-3 cycles) | 13731 |
| 14 | 10361 | 0 | 10361 |
| 10 | 8415 | 0 | 8415 |
| 5 | 5693 | 0 | 5693 |
| 3 | 4592 | 0 | 4592 |
| 2 | 4010 | 0 | 4010 |
| 1 | 4012 | 0 | 4012 |

So bit `0x04` of the inhibit mask is the only thing that stops acceleration, and with it cleared the torque
is identical to the ECD-available case. ACC also engages from standby at all these speeds with `0xEB`. The
torque build-up after engaging cannot be judged in the rig: with its fixed torque and mass inputs it is
delayed in the same way with the stock cal at 30 km/h.

## Braking requests while ECD is withdrawn latch a fault

Clearing the inhibit bit removes the switch to standby but not the consistency check. The engine then still
asks the ESP to brake when ACC_01 is negative, `ESP_Verz_TSK_aktiv` stays 0, and diagnosis 278 latches
status 3 (`acc_flow.md` §7). Emulated at 5 and 14 km/h with mask `0xEB`: 0 and -0.1 m/s² stay active, -0.2
faults after 34 cycles (0.7 s), -0.5 likewise at 14 km/h. The debounce is 30 cycles (`0x800437b2`), it never
heals (`0x800437b3`), and the input is selected by `0x80043295 = 0x84`. The request at which the brake
enable switches on depends on engine drag and vehicle mass, which the rig seeds with fixed values: with the speed really falling at 0.3 m/s², -0.3 did not switch it on
within 0.9 s.

EPB_01 braking does not avoid this. On the car (18654 ESP_05 frames, 1-14.5 km/h, EPB_01 braking, no
pedal) `ECD_nicht_verfuegbar` is 1 in all of them and `ESP_Verz_TSK_aktiv` in 2 %. The same frames show no
other obstacle: `ECD_Fehler` and `ESP_Konsistenz_TSK` are never set and `ESP_Fahrer_bremst` in 0.01 %. The
engine was in standby in all of them, so they do not show how the ESP reacts to an active engine.

## Standstill: torque is wrong at exactly 0 km/h

`80141248` computes the drive ratio `7cd2` from engine speed and vehicle speed. When the speed is exactly 0
it uses a constant (1382) instead of the saturated value (65535), 47 times too small. The torque request for
+0.3 m/s² is then 11257 after 0.1 s, against 3160 at 0.5 km/h, and keeps rising. The stock car never
regulates at 0 km/h. The ESP reports 0 until 0.33-0.56 km/h when the car moves off, so ACC must not be
active with a positive request until the reported speed is non-zero.

## Enabling acceleration below 15 km/h by calibration

It is possible in the engine with one byte. Emulated, not yet tried on the car.

| | edit | how braking below 15 km/h must be commanded |
|---|---|---|
| **A** | `0x80043422`: `0xEF` → `0xEB` | EPB_01, with `ACC_Status_ACC` = 2 (standby) in ACC_01 |
| B | A plus `0x80043295`: `0x84` → `0x80` | EPB_01, ACC_01 may stay active with the same negative request |

**A is the one to start with.** All diagnoses stay in place, and the engine does not ask the ESP to brake.
The sender must change to standby within 0.6 s when ECD disappears during a braking request, and must keep
the standstill rule above.

B was emulated from 16.5 to 12.6 km/h at -0.6 m/s², and through a stop and hold, without a fault. It removes
the detection of an ESP that does not brake when asked, **at every speed**, and it sends a TSK_02 brake
request to the ESP below 15 km/h. If the ESP answers with `ESP_Konsistenz_TSK` or `ECD_Fehler`, diagnosis
279 latches after 5 cycles. ACC_01 = 0 while EPB_01 brakes is not a substitute: the engine controller then
adds torque against the brake (request 2746 → 4108 in 1.7 s).

Block CRC (`../analysis/RE_findings_checksum.md`) to be stored at `0x80040304` after the edit:

| base image | A | B |
|---|---|---|
| original | `5D533E19` | `87CFDDD4` |
| Stage1 | `F964B2DF` | `23F85112` |
| Stage2 | `50E09E27` | `8A7C7DEA` |

## Open

- The ESP's reaction to an engine that reports ACC active below 15 km/h.
- Torque build-up when changing from standby to active below 15 km/h.
- Requests from the transmission, the driver and other torque functions are seeded as inactive.

## Comparison with MED17

The MED17.1.1 behaves the same way on its functional path: it relays ESP_05 bit 33 and has no 15 km/h
threshold of its own (`../../med17/maps/ecd_relay.md`).
