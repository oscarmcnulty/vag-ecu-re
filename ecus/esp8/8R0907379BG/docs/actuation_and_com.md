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

## Valves
The wheel valve commands are formed around `0x39720` (step time +0x338, valve current +0x32a, limit 0x2300 per wheel). `esc_valve_apply_wheel`
(`0x8fcb8`, registers 0xfff7d400/d500/d600), called from `0xa18ec`, writes them. The link between the two is not traced.

`0x9f190` is not part of this path: `0x9b8a0` passes it a copy of a data block from `0x408d1e`, not `0x403a14`, and nothing in it reads the profile.
