# From the brake request to pump and valves — 8R0907379BG

The stages after `ecd_state_machine`. Requests and arbitration are in `decel_paths.md`, message reception in
`com_routing_decoded.md`.

## The six profile values are a pump speed curve [code, emu]
`ecd_state_machine` (`0x633fc`) fills the control struct `0x403a14`: a six-point curve (x fixed at 0, 200, 400, 1200, 2000, 12000; y = the
profile at `0x403d94`) and pump timing. The values are not pressures.

| step | code |
|---|---|
| `0x42458` | takes the struct over for the pump: mode 7, pulse period limit (+0x10) and minimum on-times (+0x11, +0x12) |
| `0x543e0` | per circuit (`0x4021d0`, `0x4023b0`): fluid still needed by its two wheels, field +0xd2 (0 to 30968) |
| `0x42730` | speed = curve(fluid demand); `0x42758` takes the larger circuit into the target `0x4060e4` |
| `0x25970`, `0x25184` | pump motor states and pulse control. The speed is measured between pulses (`0x4053f8`); in mode 7 the target is limited to 300-6000, 0 = off |

Speed target by fluid demand (`emu/exp_epb_executor.py`, section 8; unit probably rpm):

| request | 0 | 200 | 400 | 800 | 1200 | 2000 | period limit |
|---|---|---|---|---|---|---|---|
| TSK_02, controller output 0 | 300 | 300 | 500 | 1300 | 2100 | 3200 | 20 |
| TSK_02, controller output 700 | 1201 | 1201 | 1201 | 1650 | 2100 | 3200 | 20 |
| EPB_01, any controller output | 0 | 0 | 500 | 750 | 1000 | 2000 | 50 |

Only TSK_02 has the additional floor from the controller output `0x403a7c` (curve `0xaeb60`: 182 gives 100, 699 gives 1200, 1398 gives 2500, 3495
gives 6000). With EPB_01 the pump stands still at small demand and runs at about half the speed at large demand.

On the car the braking under both requests grows equally fast up to a shortfall of 0.5 m/s². Above that EPB_01 is slower: about 0.75 against
1.3 m/s³ (few samples).

## From total brake force to pressure, valves and back [code, emu]
Run as a whole by `emu/exp_epb_executor.py chain`. Units: 65.36 counts/bar, 231 force counts per m/s².

| step | code | result |
|---|---|---|
| total demand | `0x9ce50` (§3 of `decel_paths.md`) | `0x405ab8` |
| axle split | `0x599fc`: `0x87fb4` calibrated shares, about 66 % front, then `0x88040`: an axle is raised to the minimum that came with the request. Fixed 40/60 only if `0x405b2d` bit 7 is clear | `0x4020d6`, `0x4021be` |
| wheel force | `0x9ead4`; `0x4a69c` combines it with ABS/ESP interventions | wheel +0x5d8 |
| pressure target | `0x16d8c`: calibration × force / 16 (48 front, 91 rear); `0x16e58` takes the larger wheel for the circuit | wheel +0x322, circuit +0xa8 |
| fluid and mode | `0x7bf64`, `0x543e0` | circuit +0xd2, +0xce |
| valve command | `0x902c4` -> per wheel `0x90680`: build `0x6efdc`, hold `0x39304`, release `0x6f0c8`; circuit valves `0x90258`, `0x65cb4` | wheel +0x338 step (12 = full), +0x32a current, +0x336 mode |
| pump | `0x42944`, `0x9b708` | target `0x4060e4` |
| pressure estimate | `0x9fee4`: pump speed -> fluid pumped into the circuit -> wheel volume +0x3a0 -> curve -> pressure +0x3a6, copied to +0x364 | |
| brake force | `0x86f14`: calibration × pressure / 1024 (342 front, 180 rear); `0x1194c` sums the wheels | +0x5aa, level `0x403df0` |

Example, EPB_01 -1.5 m/s²: front target about 12.8 bar at first, 9.6 bar once the car decelerates. The pump runs until the estimate reaches the target and then stops; with
TSK_02 it keeps idling at 300.

The estimate feeds back into the controller, so the loop closes over the ESP's own fluid model and the measured vehicle acceleration, not over a wheel pressure sensor.
The pump speed is measured from the motor voltage between pulses (`0x407fe8` × 36.95).

**Circuits**: `0x4021d0` has wheels `0x400830` and `0x400e24`, `0x4023b0` has `0x401a0c` and `0x401418`: one front and one rear wheel each. The front wheels are `0x400830` and `0x401418`.

**Not traced**: how the valve commands reach the solenoids. `0x8e7fa` copies them to wheel +0x33c for another task; the reader is not found. The functions around `0x8fcb8`
(ports 0xfff7f800, 0xfff7d400, 0xfff7d500, 0xfff7d600) are a general SPI driver with DMA, not a valve driver. The solenoid driver chips may be connected to it.

`0x9f190` is not part of this path: `0x9b8a0` passes it a copy of a data block from `0x408d1e`, not `0x403a14`, and nothing in it reads the profile.
