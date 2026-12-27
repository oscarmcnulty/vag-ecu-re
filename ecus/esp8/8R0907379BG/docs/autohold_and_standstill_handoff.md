# Standstill hold and handoff to the parking brake — 8R0907379BG (B8 Q5)

What holds the car at standstill, how the stock car hands over to the parking brake (EPB), and what `verf` tells us.
Braking down to standstill is in `decel_paths.md`.

## What can hold the car
| holder | how | limit |
|---|---|---|
| ABS hydraulics, via EPB_01 | `EPB_Verzoeg_Anf` + `EPB_Freig_Verzoeg_Anf` kept active at standstill | releases after ~5.7 s; renewable by dropping the enable for ~0.3 s, with a small jerk (`decel_paths.md` §6) |
| parking brake motors | `ACC_Betaetigung_EPB` on ACC_05, sent to the EPB (`ecus/epb/docs/acc05_epb_clamp_path.md`) | none; depends on the EPB's coding |

- The TSK_02 comfort request cannot hold: it ends at 15 km/h.
- `ESP_Autohold_aktiv` (ESP_05 bit 56) was never 1 in any capture. No Auto-Hold request was found among the received signals
  traced so far; `AWV_Halten` in ACC_10 is not unpacked in the receive code of `decel_paths.md` §2.

## Empirical stock handoff — the template (on-car CAN)

Decoded from `captures/canlog_20261017_170755.csv` (real manual drive), the one capture containing a
stock autonomous approach→EPB-handoff. Decode: ESP_05 0x106 byte7 (AH=bit0, VzEPB=bit2, verf=bit4,
StBrkP=bit5, AnfEPB=bits6-7); EPB_01 0x104 byte7 (status=bits5-6, Spannkraft=bits0-4); speed from
ESP_01 0x100 bytes[4:6] LE ×0.01 km/h.

```
VzEPB 0→1        @ ~8 km/h    EPB-assist decel flag asserts while still rolling
StBrkP present                hydraulic brake pressure
EPB status 0→2   @ ~6 km/h    EPB motor starts clamping, BEFORE full stop
→ standstill (v<0.5 km/h)
Spann ramps 2→17 over ~0.40 s clamp force builds
EPB status 2→1                latched closed at Spann=17
StBrkP 1→0       ~1.05 s later HYDRAULIC PRESSURE RELEASED — handoff complete
... hold on EPB (status=1, Spann=17) ...
drive-away: Spann 17→0 over ~0.5 s, status→0 (open)
```

Measured constants:
- Resting clamp force **Spann = 17 (0x11)** of 31 max in rlogs (21 in one CSV park).
- Clamp-force ramp **~0.40 s**; moving→closed latency after Spann hits 17 **~40 ms**.
- **EPB-closed → hydraulic-release overlap = ~1.05 s** (the ~5.7 s limit of `decel_paths.md` §6 is a different
  situation: an injected request with no parking-brake clamp).
- Release ramp on drive-away **~0.48–0.60 s** (consistent across 3 captures).

### Scan of ALL captures (both rlog routes + 5 CSVs, all buses)

- `Autohold_aktiv=1`: **zero frames anywhere** — no hydraulic AVH is ever used.
- `Anforderung_EPB=2`: **zero stock frames** → this field is for an **external requester**
  (ACC/openpilot). The stock car engages its EPB via the internal **`Verz_EPB_aktiv`** path instead.
- `Anforderung_EPB=1` (release): 3 transient frames only. `VzEPB=1`: only in the manual drive.
- `ACC_05` (0x10d): **absent on every bus** → ACC never engaged (stock ACC 30 km/h floor).
- `verf=1` throughout every healthy stop; only `verf=0` was one bench fault frame (EPB status=3).
- openpilot routes: mid-drive stops held **purely hydraulically** (continuous brake pressure, incl. a
  51 s stop); EPB clamps only at **end-of-drive park**, releases at **start-of-drive**. openpilot
  never triggers the stock auto-EPB-at-standstill path.

## `ESP_Verzoeg_EPB_verf` (ESP_05 bit 60)
**Observed:** it is 1 throughout every healthy stop. Sending a bare `ESP_Anforderung_EPB` = 2 to the EPB, by rewriting ESP_05 on its
bus, was followed by `verf` = 0 and loss of EPB_01 braking until the fault cleared; it is 1 again after each ABS boot.

**Not known:** the firmware condition behind it. The guard formerly described here (function `0x525c`, events 0x160-0x163, status bytes
`0x404344..4a`) belongs to the reception of **TSK_02**: it decides whether that message's signals are used. The bytes once taken for
the `ESP_Anforderung_EPB` and Autohold sources (`0x405e89..96`) are ACC_10 receive signals. The likely explanation for the
observation, that the EPB and ABS disagreed about who requested the clamp, is an inference from the logs only.

**Practical rules**
1. Do not rewrite ESP_05 to request a clamp. `ESP_Anforderung_EPB` is the ABS's own signal; use ACC_05.
2. Send every rewritten frame with the correct counter and checksum, without gaps or duplicates.
3. Keep the request smooth, and do not spoof wheel speeds.

## Order for a standstill hold, following the stock sequence
1. Brake to standstill with EPB_01.
2. Request the clamp through ACC_05. The stock car starts it at ~6 km/h.
3. Wait for `EPB_Status` = closed (clamp force ~17, about 0.4 s).
4. Release the hydraulic request about 1 s later, within the ~5.7 s limit.
