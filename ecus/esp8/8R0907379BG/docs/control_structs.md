# ESP decel/brake control — struct field maps — 8R0907379BG

Field maps for the key RAM structs so the raw Ghidra decompilation (`*(short*)(p + 0x46)` etc.)
reads naturally. Offsets are byte offsets from the struct base. Derived from the traced control
functions; unproven fields marked `?`.

## decel request record — 12 bytes (array built by `decel_req_assemble`, read by `decel_req_arbitrate`)
| off | type | field | notes |
|---|---|---|---|
| +0x0 | s16 | `decel_primary` | slewed request value; MAX-arbitrated (primary) |
| +0x2 | s16 | `aux_a` | winner-copied jerk/limit field |
| +0x4 | s16 | `aux_b` | winner-copied jerk/limit field |
| +0x6 | u8 | `type` | 1/2/4/5 → becomes `ecd_mode` |
| +0x8 | s16 | `decel_raw` | un-slewed value; MAX-arbitrated (secondary/preempt) |
| +0xa | u8 | `type2` | dup of type for secondary channel |
| +0xb | u8 | `mode_flag` | nonzero only for type2 (comfort) |

## `decel_arb_output` @0x405a7c (written by `decel_req_arbitrate`, shaped by `decel_hold_escalation_mgr`)
| off | field | notes |
|---|---|---|
| +0x6 | `winner_aux_a` | aux of the winning request |
| +0x8 | `winner_aux_b` | |
| +0x10 | `decel_primary_max` | winning primary deceleration |
| +0x12 | `decel_secondary_max` | winning raw/preempt deceleration |
| +0x36 | `type_secondary` | secondary winner type |
| +0x37 | `type_secondary_prev` | last cycle (preempt edge-detect) |
| +0x39 | `winner_flag` | mode flag of winner |
| +0x3a | `hold_state` | 0/1/2 escalation (decel_hold_escalation_mgr) |
| +0x3b | `flags` | bit0x20 = secondary-preempt-armed; bit0x80 = type5 enable |
Winning **type byte** is written separately to `ecd_mode` (0x405aba).

## `ecd_ctrl_struct` @0x403a14 (init `ecd_ctrl_struct_init` 0xa10d0; consumed by the pump logic, `actuation_and_com.md`)
| off | type | field | notes |
|---|---|---|---|
| +0x0 | u16 | `slot_count` | =6 |
| +0x4 | ptr | `demand_ptr` | → x values: 0, 200, 400, 1200, 2000, 12000 |
| +0x8 | ptr | `setpoint_ptr` | → y values of the pump speed curve (0x403d94) |
| +0xf | u8 | `pump_mode` | 7 = speed from the curve |
| +0x10..+0x12 | u8 | `pump_timing` | pulse period limit, minimum on-times; TSK_02 {20,5,3}, EPB_01 {50,7,7}, mode 4 {20,10,3} |

## `ecd_pressure_setpoints` @0x403d94 — the 6 pump speed values
6×s16. `ecd_emergency_pressure` sets all six = the mode 4 request value (flat). `ecd_decel_pressure_calc`
fills a ramp (default 300/300/500/2100/3200/8000). Consumed via `ecd_ctrl_struct+8`.

## Brake circuit struct @0x4021d0 and 0x4023b0
| off | field | notes |
|---|---|---|
| +0xa8 | `pressure_target` | larger target of the two wheels |
| +0xce | `mode` | 0x13 = off |
| +0xd0, +0xc0 | not known | 0x14 or 0, set by `0x6f5b8` and copied to +0xc0 |
| +0xd2 | `fluid_demand` | input of the pump speed curve |
| +0xf2 | `pumped_volume` | per estimator run |
| +0x1a6 | `pressure_estimate` | |
| +0x1c8, +0x1cc | wheel struct pointers | |

## Wheel struct @0x400830, 0x401418 (front), 0x401a0c, 0x400e24 (rear), 0x5f4 bytes
| off | field | notes |
|---|---|---|
| +0x322 | `pressure_target` | 65.36 counts/bar |
| +0x32a, +0x336, +0x338 | valve current, mode, step | step 12 = full build |
| +0x35e, +0x364 | estimated volume, pressure | working values +0x3a0, +0x3a6 |
| +0x534, +0x562 | driver brake force | from `0x5ed78` |
| +0x5aa, +0x5b0 | estimated brake force | working value, copy for the controller task |
| +0x5d8 | brake force demand | from the axle split |

## EPB_01 state struct @0x407fba (`epb_brake_state_machine` 0x5d0f8)
| off | field | notes |
|---|---|---|
| +0x0 | `target` | ~588 counts per m/s² |
| +0x2 | `hold_counter` | limit 0xfa |
| +0xa | `state` | 0x8000 idle, 0x4000/0x2000 dynamic, 0x1000 hold, 0x0800 released |
| +0xd | `allowed` | permitted transitions |
| +0xe | `flags` | bit15 = enable |

## `anb_request_struct` (mode 4, see `decel_paths.md` §7) @0x407bc4 (psVar14 in `anb_decel_request_build` 0x4bf3c)
| off | field | notes |
|---|---|---|
| +0x0 | `active_ticks` | increments while active (`*psVar14 += 1`) |
| +0xc | `press[6]?` | request pressures |
| +0x16 | u32 `status_flags` | plausibility/exit bits (0x1e..0x1d = release triggers) |
| +0x12 (short6) | `limit=0x2422` | saturation for +0x4 tick counter |
| +0xe/+0x14/+0x16 | counters | `release_ramp_ctr` saturates 0x1e=30 (graceful ramp) |
| +0x2f | u8 `state_byte` | bit0x40 target, bit0x80 → ANB enable to 0x407bbb |
Value at **0x407c0a** = requested decel/pressure broadcast to all 6 setpoints by the executor.

---
See `decel_paths.md` (pipeline), `symbols.csv` (labels).
