# From pressure setpoints to the valves — 8R0907379BG

The stages after `ecd_state_machine`. Requests and arbitration are in `decel_paths.md`, message reception in
`com_routing_decoded.md`.

## Downstream: setpoints → wheel-pressure actuation (VERIFIED chain)
```
6 pressure setpoints (0x403d94)
 → ecd_ctrl_struct (0x403a14)                          [+8 = setpoint ptr]
 → ecd_actuation_pipeline (0x9f190)  dispatches 8 substeps in order:
     ecd_mode_sync            (0x9dc8c)  reconcile mode (+0x18 = 1/2/0x10)
     ecd_press_stage_slew     (0x9576c)  PT1 slew of pressure command (0x330/0x33)
     ecd_press_stage_anb      (0x76cec)  ANB-branch pressure math, clamp +-0x2800
     ecd_press_stage_track    (0x784fc)  track vs measured wheel pressure (+0x76/+0x44/+0x46)
     ecd_press_stage_ctrl     (0x69fc0)  MAIN wheel-pressure controller: PT1 (0xd130/0xd13) + gain-curve
     ecd_press_stage_state    (0x6a35c)  apply/hold/release phase state machine (+0x13 = 1/2/3)
 → per-wheel pressure/valve DEMAND (in the pressure-controller structs)
 → [valve-current / pump-PWM driver + solenoid MMIO]   <-- pointer/ISR-indirect, not statically reached
```
All stages are pure control math (PT1 lag filters, `interp_lookup` (0x58f94) gain curves,
`mul_div_scale` (0x9720c)) over pointer-indirect RAM structs. No MMIO literal appears — the final
solenoid write is behind a RAM-pointer/hardware-ISR indirection.

## Not reached statically
The valve and pump driver is called through RAM pointers or an interrupt. The base ESC side does have a labelled valve driver,
`esc_valve_apply_wheel` (`0x8fcb8`, registers 0xfff7d400/d500/d600), called from `0xa18ec`; how the demands above get there is not traced.
`0x70ec0`, reached from `0xa0da0`, only packs a pressure value for a CAN message.

## Reproduce
`EspDecomp.java 9576c 76cec 784fc 69fc0 6a35c`.
