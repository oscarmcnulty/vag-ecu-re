# ECD_nicht_verfuegbar / 15 km/h floor — ESP8 8R0907379BG (PROVEN)

## ANSWER
**The 15 km/h ECD floor is HARDCODED in code as an immediate `#0x78`, not a calibration/coding
value.** Proven by decompilation AND confirmed empirically. Where it is set, precisely:

### The 15 km/h gate — `ecd_speed_gate` (FUN_000844fc)
```c
if ((axle_speed_a < 0x78) && (axle_speed_b < 0x78)) {   // both < 120 = 15.0 km/h  (@0x845fc/0x84608)
    ... ~30-cycle debounce countdown ...
    flag_ecd_speed_avail[1] &= 0xbf;      // CLEAR bit6  (speed NOT ok)
} else {                                  // speed >= 15 km/h
    flag_ecd_speed_avail[1] |= 0x40; *flag_ecd_speed_avail = 0x1e;  // SET bit6, reload debounce
}
```
- Speeds `axle_speed_a`=0x4022a2, `axle_speed_b`=0x402482 (signed, **0.125 km/h/bit**, so `0x78`
  = 120 = exactly **15.0 km/h**; unit verified via vw_mlb.dbc `ESP_v_ref` scale 0.125).
- Clean threshold + short debounce, **NO 25 km/h hysteresis** — matches the observed behavior.
- Output: **`flag_ecd_speed_avail` (0x403da9) bit6** = "vehicle speed >= 15 km/h".

### The ECD function it disables — `ecd_decel_pressure_calc` (FUN_0006de38)
Reads `*flag_ecd_speed_avail(0x403da9) & 0x40`:
- **bit6 == 0 (speed < 15 km/h) -> ZEROS the first three pump speed setpoints** (iVar2+8/10/0xc = 0):
  ECD produces no deceleration -> **ECD unavailable**.
- bit6 == 1 (speed >= 15) -> computes ECD decel pressures (300..0xc80=3200..8000).

So **below 15 km/h the ESP's Electronic Controlled Deceleration is switched off**, which is
reported to the engine as `ECD_nicht_verfuegbar` on ESP_05. THIS is "where the 15 km/h minimum
speed for ECD is set."

## Empirical confirmation (comma logs, opendbc)
ESP_05 (CAN 0x106) `ECD_nicht_verfuegbar` (byte4 bit1): `0->1` @15.21 km/h (down), `1->0` @15.14
km/h (up) across 4 logs — a clean ~15 km/h threshold. Matches the hardcoded `0x78` + short debounce.

## CAN egress
`ECD_nicht_verfuegbar` = ESP_05 byte 4 bit 1, sent by this ECU. It is `0x408400` bit 4, which
`0x44ae4` recomputes every cycle from speed and mode; the full chain is in `decel_paths.md` §3.

## Flashing the threshold
Four immediates carry the 15 km/h (0x78) limit, one byte each (0.125 km/h per bit):

| addr | instruction | patch byte |
|---|---|---|
| 0x845fc | `cmp r4,#0x78` (`ecd_speed_gate`) | 0x845ff |
| 0x84608 | `cmp r0,#0x78` (`ecd_speed_gate`) | 0x8460b |
| 0x0d1bc | `cmp r2,#0x78` (`veh_ref_speed_calc`) | 0x0d1bf |
| 0x0d1c8 | `cmp r0,#0x78` (`veh_ref_speed_calc`) | 0x0d1cb |

The first pair is the ECD gate; the second drives the general 15/25 km/h hysteresis in `flag_speed_status` bit2. Lowering the gate alone
is not enough for TSK_02: its requester `0x44ae4` has its own 15.0 km/h limit (0xF0 on the mean wheel speed in 1/16 km/h).
Both flash blocks are RSA-1024 signed (`signature_analysis.md`), so a patched image also needs a bootloader bypass.

## What the gate does and does not affect
Only the comfort profile (mode 2, substate 2 = TSK_02) reads the flag. EPB_01 uses substate 3 and brakes to standstill.
See `decel_paths.md` for all request paths.
