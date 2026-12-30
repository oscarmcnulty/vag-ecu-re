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

Clearing the inhibit bit removes the switch to standby but not the consistency check. When a negative request
needs more than engine drag, the engine still asks the ESP to brake, `ESP_Verz_TSK_aktiv` stays 0, and
diagnosis 278 latches status 3 after 30 cycles (`acc_flow.md` §7). It never heals (`0x800437b3`); its input is
selected by `0x80043295 = 0x84`. Emulated with mask `0xEB`:

| start | request | car | result |
|---|---|---|---|
| 14 km/h | -0.6 | decelerates as asked | no brake request within 1.2 s |
| 14 km/h | -1.5 | decelerates as asked | brake request after 0.20 s, fault after 0.84 s |
| 5, 14 km/h | -0.2 | speed constant, brake pressure present | fault after 0.7 s |
| 18 km/h | -1.2 | braking continues through 15 km/h | fault 0.6 s after ECD is withdrawn |

The point where the brake request starts depends on engine drag and vehicle mass, which the rig seeds with
fixed values, so no negative request should be treated as safe.

EPB_01 braking does not avoid this. On the car (18654 ESP_05 frames, 1-14.5 km/h, EPB_01 braking, no
pedal) `ECD_nicht_verfuegbar` is 1 in all of them and `ESP_Verz_TSK_aktiv` in 2 %. The same frames show no
other obstacle: `ECD_Fehler` and `ESP_Konsistenz_TSK` are never set and `ESP_Fahrer_bremst` in 0.01 %. The
engine was in standby in all of them, so they do not show how the ESP reacts to an active engine.

## How the engine notices that the ESP did not brake

The ESP sends no refusal. The engine compares its own request with four ESP_05 bits (sources in the ESP:
`../../esp8/8R0907379BG/docs/decel_paths.md` §3) and with the measured acceleration:

| feedback | when below 15 km/h | engine reaction |
|---|---|---|
| `ECD_nicht_verfuegbar` = 1 | always | stock: standby, no fault. With `0xEB`: ignored by the state machine |
| `ESP_Verz_TSK_aktiv` = 0 while the engine asks | whenever a brake request exists | diagnosis 278 after 30 cycles, 0.6 s: status 3, latched |
| `ESP_Konsistenz_TSK` = 1 | not caused by speed: TSK_02 reception error, or a request beyond -3.5 m/s² | diagnosis 279 after 5 cycles, 0.1 s: status 3, latched |
| `ECD_Fehler` = 1 | an emergency request missed its target, or ACC active at 10 km/h or less for 15 cycles | diagnosis 279, as above |
| car accelerates 1.5 m/s² above the setpoint | possible downhill or with wrong torque | diagnosis 290 / 291 after 125 cycles, 2.5 s |

Emulated for the first four rows. In the stock car the first row acts within two cycles and removes the request, so 278 is
not reached; it becomes reachable with `0xEB`. All of them are evaluated in the engine. The ESP stores no event for an
ignored request.

A second ECD input exists: `8013b0ec` debounces the same bit for 5 cycles into `a558`, which clears `a547`. With ACC coded this
changes neither state nor torque (emulated with `a572` = 0 and 1); it serves plain cruise control. Likewise trouble codes `0x93`
(`ESP_Konsistenz_TSK`) and `0xC2` (`ECD_Fehler`) in `80167980` are only evaluated when plain cruise control is coded.

## Standstill: torque is wrong at exactly 0 km/h

`80141248` computes the drive ratio `7cd2` from engine speed and vehicle speed. When the speed is exactly 0
it uses a constant (1382) instead of the saturated value (65535), 47 times too small. The torque request for
+0.3 m/s² is then 11257 after 0.1 s, against 3160 at 0.5 km/h, and keeps rising. The stock car never
regulates at 0 km/h. The ESP reports 0 until 0.33-0.56 km/h when the car moves off, so ACC must not be
active with a positive request until the reported speed is non-zero.

## Enabling acceleration below 15 km/h by calibration

One byte makes the engine accept it, confirmed on the car: with edit A the engine went active at 3.9 km/h and
raised its torque request from 64 to 131 Nm. **The ESP does not accept it below about 10 km/h.** It reports a fault after the engine
has sent `TSK_Status_GRA_ACC_01` = 1 for 15 cycles at 10 km/h or less (`0x7ba80`,
`../../esp8/8R0907379BG/docs/decel_paths.md` §3). On the car `ECD_Fehler` came 0.36 s after the status, diagnosis 279
latched ACC 0.14 s later, and ACC stayed off until the next ignition cycle. So with A alone the usable gain is
10-15 km/h, which has not been driven yet; below that the engine must stay in standby, or edit C must hide the status from the ESP.

| | edit | how braking below 15 km/h must be commanded |
|---|---|---|
| **A** | `0x80043422`: `0xEF` → `0xEB` | EPB_01, with `ACC_Status_ACC` = 2 (standby) in ACC_01 |
| **B** | A plus a low-speed point in the brake-enable curve, below | EPB_01; standby only while crossing 15 km/h under braking, then ACC_01 may stay active with the same negative request |

**A is the one to start with.** The sender must change to standby within 0.6 s when ECD disappears during a
braking request, and must keep the standstill rule above.

**B: no new ESP brake request below about 16.5 km/h.** The engine asks the ESP to brake only when the force
demand falls below a threshold curve over speed (`0x80061000`, axis `0x8005a504`, read only by `8013c5d4`;
result `7ca6`).

| address | u16 stock | edited | meaning |
|---|---|---|---|
| `0x8005a506` | 0 | 1600 | axis point 1, 16 km/h |
| `0x8005a508` | 3000 | 1700 | axis point 2, 17 km/h |
| `0x80061000` | `0x7FD8` (-40) | `0x58F0` (-10000) | threshold at and below point 1 |

Emulated against the same runs without the curve edit: -1.5 from 14 km/h and -2.5 at 8 km/h make no brake
request and no fault, a stop and hold likewise; braking at 25 km/h and acceleration through 15 km/h are
normal. The threshold between 17 and 50 km/h shifts by at most 5 counts. EPB_01 must already be braking at
17 km/h, because new TSK_02 braking no longer starts below that.

The curve does not end a request that is already active: `d0001181` holds it while
`ESP_Status_Bremsdruck = 1`, and EPB_01 braking keeps that set. Braking through 15 km/h therefore still
faults. 8 cycles (160 ms) of `ACC_Status_ACC` = 2 clear the hold.

**C: A plus hiding the ACC status from the ESP below 15 km/h.** No calibration value does this: every state that
delivers ACC torque sends status 1, and state 2 ramps the torque to 0. It is a code change in the TSK_02 packer
`80137a00`. The 44 bytes at `0x80137b9a` that build byte 6 of the frame contain redundant stores; rewritten, they
leave room for the condition, so no free flash and no hook are needed:

- `a5a2` (ECD unavailable, debounced) = 1 and status not 3: `TSK_Status_GRA_ACC_01` = 0 and
  `TSK_Zwangszusch_ESP` = 0, as the stock engine sends in standby. The brake fields are not touched.
- otherwise the frame is unchanged.

```
0x80137b9a: d902626214207609082f8f3f0011df31050016fc2cf2820986588669867aa698a6a802802860000000000000
```

TSK_04 is built by `80137d0c` and still carries the real status, which is what openpilot and its panda safety code read.
Emulated against the stock packer (`../ghidra_scripts/EmuTsk02StatusPatch.java`): 1500 cases, no deviation, checksum
right, not slower. The internal checks (diagnoses 278, 279) do not read the frame and work as before. CRCs on the
original image: CAL `5D533E19`, ASW `C0787984` at `0x80080304`. Written to the car with
PCMflash; the CVN confirms it (`../analysis/mode09_calid_cvn.md`). Driven for 11.7 min (route 000003f8): ACC active for 31 s
below 10 km/h with status 0 on TSK_02 throughout, no ESP or engine fault. In 54 s of acceleration below 15 km/h the car followed the request
with 0.85 s lag, 0.31 m/s² rms and about half the requested variation. Not known: whether the ESP has another check that notices ACC torque without a status.

Clearing bit `0x04` of `0x80043295` would also avoid the fault, but removes the detection of an ESP that does
not brake when asked at every speed. ACC_01 = 0 while EPB_01 brakes is no substitute either: the engine
controller then adds torque against the brake (request 2746 → 4108 in 1.7 s).

Block CRC (`../analysis/RE_findings_checksum.md`) to be stored at `0x80040304` after the edit:

| base image | A | B |
|---|---|---|
| original | `5D533E19` | `0FE2AABF` |
| Stage1 | `F964B2DF` | `ABD52679` |
| Stage2 | `50E09E27` | `02510A81` |

## Open

- The ESP's reaction to an engine that reports ACC active between 10 and 15 km/h. No check is known there.
- Torque build-up when changing from standby to active below 15 km/h.
- Requests from the transmission, the driver and other torque functions are seeded as inactive.

## Comparison with MED17

The MED17.1.1 behaves the same way on its functional path: it relays ESP_05 bit 33 and has no 15 km/h
threshold of its own (`../../med17/maps/ecd_relay.md`).
