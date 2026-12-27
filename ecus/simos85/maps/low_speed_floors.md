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
then continued at the test speed. Request +1.0 m/s², final torque request `7ce0`:

| km/h | ECD available | ECD withdrawn, `0x80043422 = 0xEF` (stock) | ECD withdrawn, `0xEB` | engage from standby, `0xEB` |
|---|---|---|---|---|
| 20 | 14552 | 0 (standby after 2–3 cycles) | 14552 | engages |
| 14 | 11062 | 0 | 11062 | engages |
| 10 | 8781 | 0 | 8781 | engages |
| 5 | 5904 | 0 | 5904 | engages |
| 3 | 4722 | 0 | 4722 | engages |
| 2 | 4098 | 0 | 4098 | engages |
| 1 | 3856 | 0 | 3856 | engages |

So bit `0x04` of the inhibit mask is the only thing that stops acceleration, and with it cleared the torque
is identical to the ECD-available case. +0.3 and +2.5 m/s² (limited to +2.0) behave the same way at 5 and
20 km/h. At exactly 0 km/h the rig uses a fallback drive ratio, so its torque value there is not
representative; ACC stayed active, but starting from standstill is **open**.

## Braking requests while ECD is withdrawn latch a fault

Clearing the inhibit bit removes the switch to standby but not the consistency check. The engine then still
asks the ESP to brake when ACC_01 is negative, the ESP does not, and diagnosis 278 latches status 3
(`acc_flow.md` §7). Emulated with ECD withdrawn, `ESP_Verz_TSK_aktiv = 0` and mask `0xEB`:

| ACC_01 request | 5 km/h | 14 km/h |
|---|---|---|
| +1.0, 0, −0.1 m/s² | stays active | not run |
| −0.2, −0.5, −1.0 m/s² | status 3 after 34 cycles | status 3 after 34 cycles (−0.2, −0.5, −1.5) |

The debounce is 30 cycles (`0x800437b2 = 30`), it never heals (`0x800437b3 = 0xFF`), and the input is
selected by `0x80043295 = 0x84`. The stock car cannot reach this, because it goes to standby first. The
exact request that switches the brake enable on depends on engine drag and vehicle mass, which the rig
seeds with fixed values.

Consequence: keeping ACC active below 15 km/h also requires that ACC_01 is not negative there, or that this
diagnosis is dealt with. The available cals are listed in `edit_targets.md`.

## What the emulation does not cover

- Vehicle speed and measured acceleration are held constant; there is no vehicle model, so the slow deviation
  diagnoses 290 and 291 (125 cycles) have not been exercised.
- Requests from the transmission, the driver and other torque functions are seeded as inactive.
- The ESP's own reaction to an engine that stays active below 15 km/h.

## Comparison with MED17

The MED17.1.1 behaves the same way on its functional path: it relays ESP_05 bit 33 and has no 15 km/h
threshold of its own (`../../med17/maps/ecd_relay.md`).
