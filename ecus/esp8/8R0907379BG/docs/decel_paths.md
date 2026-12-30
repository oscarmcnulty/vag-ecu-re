# How the ESP8 brakes on request — 8R0907379BG (B8 Q5)

The canonical description of external deceleration requests: which CAN messages command braking, how they are arbitrated and
executed, what happens at 15 km/h and at standstill, and how the car responds. The gate itself is in `ECD_path.md`; the
handoff to the parking brake is in `autohold_and_standstill_handoff.md`.

Evidence tags: **[code]** read from the image, **[emu]** reproduced by `emu/exp_epb_executor.py`, **[car]** measured in
drive logs. Addresses are `.bin` offsets; flash *pointers* and calibration need the base correction in `RE_findings.md`.

## 1. Summary
| CAN message | request | arbiter id | below 15 km/h |
|---|---|---|---|
| **TSK_02** 0x10C (engine ECU) | `TSK_Verzoeg_Anf`: cruise/ACC comfort braking | 2 | **no**, dropped between 15.1 and 14.9 km/h [emu], 15.0-15.2 [car] |
| **EPB_01** 0x104 | `EPB_Verzoeg_Anf` + `EPB_Freig_Verzoeg_Anf`: "lever held" dynamic braking | 3 | **yes**, down to standstill [emu, car] |
| **ACC_10** 0x117 | `ANB_Zielbrems_Teilbrems_Verz_Anf` + releases | 0x17 / 0x18 (0x14, 0x19) | **yes, but only for 2.02 s**, then blocked until 20 s after the request ends (§3b) [emu, car] |

ACC_01 and ACC_05 are not brake requests to this ECU: ACC_05 is not received, and ACC longitudinal reaches the ESP as TSK_02.

EPB_01 is therefore the request to use at low speed. It is a closed-loop deceleration request, tracked well while moving. Two
fixed behaviours at standstill are not under the requester's control: a hard hold application (§5) and a release after
about 5.7 s (§6).

## 2. From CAN to a common deceleration target [code]
All three messages use the same static path. No runtime object table is involved.

| step | code | TSK_02 | ACC_10 | EPB_01 |
|---|---|---|---|---|
| frame copy | `0xa7d8` | `0x405f54` | `0x405f68` | `0x405f7c` (byte 0 at +0x13) |
| unpack bits | `0x6b00`, continued in `0x81b0` | `0x405e6f..74` | `0x405e88..94` | `0x405e76..7f` |
| scale | `0x525c` / `0x41c4` | `0x408a7a`, enable `0x408a7d` | `0x408a9e`, releases `0x408a9b`/`9c` | `0x408a82`, enable `0x408a84` |
| condition | `0x2c554` | `0x40551a`, `0x4055e6` bit4 | `0x40551c`, `0x405530` | `0x40550c`, `0x4055e7` bit3 |
| requester | | `0x44ae4` -> `0x407580` | `0x39932` -> `0x407514`, `0x4b240` -> `0x407536` | `0x5d0f8` -> `0x407fba` |

- The bit positions match the DBC: 11 of 11 extracted ACC_10 fields, all TSK_02 and all EPB_01 fields.
- All three are converted to the same unit, about **588 counts per m/s²**, negative = braking.
- In ACC_10, `ANB_Teilbremsung_Freigabe` releases the 0x17 requester and `ANB_Zielbremsung_Freigabe` the 0x18 requester;
  `AWV2_Freigabe`/`AWV2_Ruckprofil` go to 0x14, `AWV1_Anf_Prefill` to the prefill function `0x6274c` (§3b). `AWV_Vorstufe`, `AWV_Halten` and `AWV1_ECD_Anlauf` are **not unpacked** here,
  so no effect should be expected from them.

## 3. Arbitration and execution [code, emu]
1. `0x457c0` compares about 12 requesters; the **lowest (most negative) target wins**. Target `0x403ddc`, winner id `0x403e20`.
2. `0x57044` (`decel_stage_writer`) is the controller: error = measured acceleration `0x403dd0` - target, output `0x403a76`.
   In steady state it asks for about 230 counts per m/s², the gain the software itself assumes.
3. `0x64ce4` double-buffers the output and copies the winner id to the ECD substate `0x403e2a`.
4. `0x7f4ec` -> `0x86798` -> `0x94a70` -> `0x9b7b4`: a second arbitration between four *typed* sources; the largest value wins and its
   type becomes `ecd_mode` (`0x405aba`).

| type = mode | source | content |
|---|---|---|
| 2 | `0x403a40` | the CAN requests above; the substate is the winner id |
| 1 | `0x403fac` | hold level generator (§5) and other internal requests |
| 4 | `0x407bb4` from `0x4bf3c` | internal high-speed function, see §7 |
| 5 | `0x403d76` | never written on this variant |

5. `0x633fc` (`ecd_state_machine`) picks the pump speed profile by mode and substate:

| mode / substate | profile (6 setpoints) | reads the 15 km/h flag |
|---|---|---|
| 2 / 2 (TSK_02) | `0x6de38` ramp | **yes**: zeroes setpoints below 15 km/h |
| 2 / 3 (EPB_01) | 0, 0, 500, 1000, 2000, 2500 | no |
| 2 / 0x17 (ACC_10) | `0x6e014`: 1001, 1450, 2400, 4050, ... | no |
| 1 / 3, 0x11, 0x12 | all six = requested value | no |
| 4 | `0x9c788`: all six = requested value | no |

TSK_02 is gated twice: its requester `0x44ae4` also needs a mean wheel speed above 0xF0 = 15.0 km/h.

**A TSK_02 request below 15 km/h is ignored without a fault** [emu]. A request that is active when the speed drops is
released with a ramp, one that arrives later never starts. No diagnosis event is reported, and only the received value and
cleared intermediates differ in RAM from a run without a request. The request is not remembered as refused: if it is still
present above 15 km/h, braking starts again. With EPB_01 active at the same time, EPB_01 wins. `0x408400` bit 4 is set from the
speed alone. Independent of speed, a request stronger than -3.5 m/s² reports event `0x1a7`; the code has a second limit at
-2.5 m/s² that was not reached in emulation.
6. The setpoints are a pump speed curve; the pump logic evaluates it against the fluid demand (`actuation_and_com.md`).

### What the ESP reports back in ESP_05 [static, emu]
The frame is built at `0x201e`-`0x24e2` (task `0x1f12`, checksum `0x5f3be`). It has no "request refused" flag:

| ESP_05 bit | source | meaning |
|---|---|---|
| byte 3 bit 3 `ESP_Verz_TSK_aktiv` | `0x4039f4` bit 12, copied by `0x47bd0` to `0x408aa0` | the TSK_02 requester is active. 0 below 15 km/h once the release ramp ends. EPB_01 has no effect on it: with both requests at 15-20 km/h EPB_01 wins and it stays 1, with EPB_01 alone it is 0 |
| byte 4 bit 1 `ECD_nicht_verfuegbar` | `0x408400` bit 4, copied by `0x327c4` to `0x407320`; or an ECD error event | `0x44ae4` sets it in every cycle in which the speed is below 15 km/h or the mode is not 0x10, with or without a request |
| byte 3 bit 5 `ESP_Konsistenz_TSK` | OR of events `0x160`-`0x164` and `0x1a7` | TSK_02 was received wrongly, or it asked for more than -3.5 m/s². Speed plays no part |
| byte 4 bit 0 `ECD_Fehler` | event `0x165` XOR `0x166`, or `0x4059e0` = 1 | an emergency requester (arbiter id 0x17 or 0x18) wins but the car decelerates too little for 25 or 50 cycles |

**ACC active at walking speed is a fault** [static, car]. `0x7ba80` (called by `0xa24f4`) looks at `TSK_Status_GRA_ACC_01` == 1
(`0x405e70` -> `0x407271`). While it is set and the mean wheel speed `0x4066e0` is at most `0xA1` (10.06 km/h), or one of the flags
`0x404514`/`0x404516` is set, the counter `0x409284` runs. At 15 it reports event `0x241`. On the car, with an engine calibrated to
stay active, the status was sent from 3.9 km/h and `ECD_Fehler`, `ESP_KD_Fehler` and `ESP_Systemstatus` came 0.36 s later, without any
brake request on TSK_02 or EPB_01. `ECD_Fehler` and `ESP_Systemstatus` were 0 again after an ignition cycle, `ESP_KD_Fehler` was not. How event `0x241`
reaches `ECD_Fehler`, what the two flags are and the cycle time are not traced.

A refused brake request below 15 km/h therefore shows only as `ECD_nicht_verfuegbar` = 1 together with `ESP_Verz_TSK_aktiv` = 0. What the
engine makes of it is in `../../../simos85/maps/low_speed_floors.md`.

**TSK_02 and EPB_01 are controlled differently** [emu, `0x57044`; car]. EPB_01 gets most of its brake level at once from the request (343 counts for
-1.5 m/s²) plus an integral part. TSK_02 has no direct part and only integrates. Change of the output in m/s³ for a constant error:

| error in m/s² (+ = brakes too little) | -0.4 | -0.2 | -0.1 | 0.1 | 0.22 | 0.23 | 0.4 | 1.0 |
|---|---|---|---|---|---|---|---|---|
| TSK_02 | -1.11 | -0.60 | -0.30 | 0 | 0 | 0.60 | 1.04 | 2.68 |
| EPB_01 | -0.40 | -0.18 | -0.11 | 0.11 | 0.22 | 0.25 | 0.40 | 1.00 |

So with TSK_02 the ESP accepts up to 0.22 m/s² too little braking, but reduces any excess. The output may lead the brake level `0x403df0` by about 220 counts
(about 1 m/s²); beyond that the integrator stops.

**The brake level is not measured** [code, emu]. `0x403df0` comes from the ESP's own estimate of the wheel pressures, which it calculates from pump and valve activity
(`actuation_and_com.md`). The only pressure input found on this path is the driver's brake pressure (`0x40545c`).

On the car `ESP_Verz_TSK_aktiv` follows the enable in 20-40 ms and nothing happens for about 0.3 s. A steady request is then met to within 0.09-0.17 m/s²
(car's sensor). While the request is still growing the car stays behind: in the takeover (route 000003f8, about -0.5 m/s³) by 0.35-0.6 m/s² above 20 km/h.
The effect on speed and distance is in `../../../simos85/maps/acc_flow.md` §9.

**EPB_01 starting while TSK_02 brakes firmly gives a dip** [car]. The relay starts EPB_01 at 20 km/h. In 11 handovers with more than 1.2 m/s² requested the deceleration (ESP sensor)
falls from 1.49 to 1.22 m/s², starting about 100 ms after the switch, and takes 0.7-1.0 s to recover although both requests stay equal. Steady TSK_02 braking above 20 km/h does not show
this (34 windows: 0.06 stronger, sd 0.13). Engine torque changes by about 1 Nm, the gear stays, and the converter opens only 0.7-0.9 s later, so the brakes lose the force, not the drivetrain.

| brake force before the switch | n | change on the car | emulated ESP with brakes as strong as it assumes |
|---|---|---|---|
| below 0.5 m/s² | 14 | 0.00 | 0.20 stronger |
| 0.5-1.05 m/s² | 8 | 0.09 stronger | 0.24 stronger |
| above 1.05 m/s² | 6 | **0.33 weaker** | 0.14 stronger |

**Cause: EPB_01 does not take over what the TSK_02 integrator has learned** [code, emu, car]. Both requests use the same controller `0x57044` and the same integrator `0x403a48`, but with
different settings:

| | TSK_02 | EPB_01 |
|---|---|---|
| direct part, request x 231 counts per m/s² (`0x403a60`) | off | on |
| proportional gain (`0x403aa8`) | 193 | 161 |
| integral gain (`0x403aa6`) | 22 | 8 |
| steady braking comes from | the integrator, so it contains whatever this car, slope and brake temperature need | the assumed 231 counts per m/s²; the integrator only corrects slowly |

In the first cycle of EPB_01 the requester `0x5d0f8` chooses how the controller starts (`0x5d4cc`-`0x5d516`):

| EPB_01 in the cycle before | bit set | integrator |
|---|---|---|
| not requested | `0x403ba6` bit 4 | **set to 0**: output = direct part only |
| already requested while another request won | `0x403ba3` bit 6 | set so that the output continues from the present brake level `0x403df0` |

On the car EPB_01 starts equal to or up to 0.05 m/s² stronger than TSK_02 (its steps are coarser, and equal goes to EPB_01), wins at once and always gets the first case. The braking then jumps to the assumed
value: weaker if TSK_02 had needed more, stronger if it had needed less. The recovery is slow because of the small integral gain.

Emulated at -1.6 m/s² (`exp_epb_executor.py handover`), real brakes 0.75 x the assumed strength: 1.60 -> 1.24 m/s², output 461 -> 386. If EPB_01 is requested weaker than TSK_02 for one cycle first: 1.60 -> 1.58.
With brakes 1.25 x as strong the same reset makes the car brake harder (1.59 -> 1.83).

Checked on the car: the controller replayed with the logged speed gives the output step at each handover. It agrees with the measured change (22 handovers, correlation 0.80; among the 12 with the same
-0.5 m/s² request 0.79, chance 0.001), though the replay exaggerates the size. In closed loop, 16 handovers, the brake strength decides:

| real / assumed brake strength | firm, simulated (car -0.17) | gentle, simulated (car -0.01) | correlation | mean error while EPB_01 brakes |
|---|---|---|---|---|
| 1.00 | +0.22 | +0.14 | 0.54 | -0.41 |
| 0.75 | +0.04 | +0.07 | 0.84 | -0.21 |
| 0.60 | **-0.13** | **0.02** | 0.87 | -0.07 |

So the brakes give clearly less than the ESP assumes; about 0.6 fits here, the small model below gives 0.75 (it does not use the TSK_02 phase, which cannot show the strength). The figure includes errors of the coasting model. The case "requested weaker first" is
emulated only; no log contains it.

The start rule is general: the TSK_02 requester `0x44ae4` contains the same choice (`0x403b43` bit 6 if it was already requested while another request won) [code].

**A second effect slows the recovery** [emu]: after the switch the pump stands still until the EPB_01 output is about 50-65 counts (0.25 m/s²) above the estimated brake level. Until then a growing
output does not raise the force.

**Small model without firmware**: `emu/brake_loop_model.py` contains the winner rule, both sets of gains, the dead band, the start rule and a fitted brake build-up. It follows 8 emulated runs to 0.08 m/s² rms.
With a directory of extracted logs it predicts the handovers. One brake strength is used for all stops, taken from the other firm stops after their switch; only the coasting error comes from the TSK_02 phase of the stop itself.

| 27 handovers, change of deceleration after the switch | 10 firm, 0.1-0.4 s | 10 firm, 0.5-0.9 s | 17 gentle, 0.1-0.4 s | correlation with the car | error in the first second, firm |
|---|---|---|---|---|---|
| car | -0.17 | -0.07 | +0.01 | | |
| model with the reset, strength 0.75 | -0.15 | -0.13 | +0.02 | 0.72 | 0.21 m/s² rms |
| model with the integrator carried over, best strength 1.05 | +0.05 | +0.04 | +0.01 | 0.10 | 0.28 m/s² rms |

**The strength must not be fitted on the TSK_02 phase** [emu, car]. The TSK_02 integrator reaches the target with any brake strength, so that phase hardly shows it (rms 0.136 at 0.55, 0.148 at 0.70). The level replayed
there is just as uncertain: an error of +-0.05 m/s² in the logged acceleration moves it from 1.9 to 3.3 m/s² before the switch in the firm stops of route 000003f8, but only from 2.0 to 2.15 after it, because the direct
part of EPB_01 anchors it. A strength taken from the TSK_02 phase comes out too low (0.55), and the model then predicts too large a drop and too slow a recovery. Direct EPB_01 starts in the same route give 0.71
(median of 5, 0.34-1.09).

**Dip or no dip** [code, car]. EPB_01 always jumps to its own first level (direct part + proportional part, about 0.9-1.1 x the request). The braking drops only if the car needed more than that, and grows if it needed less. Of 13
handovers with more than 0.9 m/s² requested, 8 needed more (car: 0.26 m/s² less braking after 0.1-0.4 s) and 5 needed less (0.13 more); correlation 0.67, chance 0.008. The stops at 180 and 606 s of route 000003f8 belong to
the second group. TSK_02 was 0.33 and 0.38 m/s² short of the request there, because it only integrates and conditions had just changed: at 180 s the engine drag fell by 0.3 m/s² in the last 1.2 s, at 606 s the request rose from
-0.98 to -1.30 in 0.7 s.

**Braking error and its parts** (m/s², actual minus requested, + = too little; `brake_loop_model.py`, one mechanism removed after the other)

| | firm: first 1 s of TSK_02 | rest of TSK_02 | 0-0.5 s after the switch | 0.5-1 s | gentle: same four |
|---|---|---|---|---|---|
| car | +0.38 | +0.20 | +0.39 | +0.35 | +0.20 / -0.01 / +0.03 / +0.07 |
| model | +0.30 | +0.10 | +0.26 | +0.29 | +0.14 / +0.05 / +0.04 / +0.06 |
| model without the integrator reset | +0.32 | +0.11 | +0.07 | +0.11 | +0.16 / +0.06 / +0.07 / +0.10 |
| and brakes as strong as assumed | +0.23 | +0.07 | +0.04 | +0.09 | +0.12 / +0.04 / +0.06 / +0.08 |

The reset costs a firm stop 0.18-0.19 m/s² in the first second, only because the brakes are weaker than assumed: with full strength the reset alone gives -0.02 / +0.05. The pump standstill is part of this (0.03 / 0.08).

**Not explained:** 0.06-0.13 m/s² of the mean error in firm stops; single stops deviate by 0.20-0.24 m/s² rms. Part of it is the coasting model, which expects the drag to weaken when the converter opens or the gearbox
shifts 3-2 (0.66-0.84 s after the switch); while braking the car shows only about 0.4 of that change.

Ruled out as cause of the recovery:

| idea | result |
|---|---|
| EPB_01 requested before it wins (no reset) | no. TSK_02 (14.1 counts per step) and EPB_01 (28.2) decode to equal counts for equal requests, and the first EPB_01 frame was at least as strong as TSK_02 in every firm stop |
| parking brake | 0 kN in all frames above 3 km/h |
| engine inertia | 0.27 kg m², fitted on driving without brakes; its effect here is only 0.04 m/s² |
| converter opening (`GE_Status_Kupplung` in Getriebe_01: 0 open, 1 regulated, 2 closed) | opens at 0.66-0.84 s, engine and turbine speed separate at 0.74-1.26 s; the braking starts to return at 0.2-0.4 s |
| 4-3 downshift ending at the switch | alone 0.04 m/s² or less over 17 shift ends while braking without a handover |
| the ESP compensates engine torque | not found: none of 190 inputs that the emulation leaves at 0, changed one at a time, alters the controller output, except the hold timer, which ends the request |

More overlap alone does not help: the requests are never added, the stronger one wins. The speed does not matter either: the handover is identical from 16 to 40 km/h [emu]. The pump stops and the circuits go from
mode 5 to 14 at the switch (+0xce); with a carried-over level this happens without a drop.

## 3a. The whole chain in closed loop [emu]
`emu/exp_epb_executor.py chain` runs everything from the received value to the estimated brake force in firmware code, including the ESP's own acceleration measurement.
Simulated by us: the vehicle (231 counts per m/s², 50 ms lag, no engine) and the pump motor (40 ms lag).

**Measured acceleration** `0x403dd0` [code, emu]: `0x1194c` derives it from the wheel speed `0x406694` and filters it. After a step in deceleration it shows 63 % after
0.24-0.28 s and 90 % after 0.42-0.46 s. The controller therefore works with an acceleration about a quarter of a second old, which makes it overshoot.

18 km/h, request as a step:

| request | half reached after | at 0.4 s | at 0.8 s | at 1.5 s | strongest |
|---|---|---|---|---|---|
| TSK_02 -0.5 / -1.0 / -2.0 | 0.30 / 0.30 / 0.28 s | -0.45 / -0.97 / -1.65 | -0.56 / -1.12 / -1.99 | -0.51 / -1.04 / -2.02 | -0.61 / -1.14 / -2.10 |
| EPB_01 -0.5 / -1.0 / -2.0 | 0.24 / 0.30 / 0.40 s | -0.56 / -0.89 / -1.02 | -0.65 / -1.40 / -2.41 | -0.59 / -1.29 / -2.28 | -0.65 / -1.40 / -2.42 |

From a step TSK_02 passes the target and settles on it, so its dead band leaves no shortfall here. EPB_01 overshoots more and comes back slowly. The first 0.1 s passes while the
pump runs up and the first fluid only closes the gap at the pads.

**Against the car**: 38 logged braking phases of up to 4 s, above 5 km/h. The emulated ESP gets only the logged requests and brakes its own simulated car. Coasting comes from the driveline model, set to
the logged deceleration just before braking.

| | simulation: correlation | rms error | mean error | request alone: correlation | rms error |
|---|---|---|---|---|---|
| TSK_02 | 0.86 | 0.23 m/s² | -0.06 | 0.75 | 0.32 m/s² |
| EPB_01 | 0.89 | 0.34 m/s² | -0.22 | 0.90 | 0.30 m/s² |

These figures assume brakes exactly as strong as the ESP does; about 0.6 fits the car better (§3) and removes most of the excess with EPB_01.
For TSK_02 the simulation is better than assuming that the car follows the request. For EPB_01 it is not: it brakes 0.22 m/s² too much. The simulated speed error grows to
0.7 / 1.4 / 2.3 km/h rms after 1 / 2 / 3 s, mostly too slow (mean -0.6 / -0.9 / -1.4). Not separated: coasting model, force scale, and the simple vehicle and pump.

Feeding the logged acceleration instead of closing the loop cannot give the absolute brake force: the controller integrates every small difference between the real and the assumed
brakes, and the force drifts away (up to 4.8 against 2 m/s² in an ACC_10 braking that the closed loop meets on average).

**Timing** [code, car]. The controller period is 20 ms: the time limits of ACC_10 (§3b) agree with the car to one cycle. One controller run per 4 fast ticks and 2 estimator runs is enforced by
`0x8e6d0`, so a fast tick is 5 ms.

## 3b. ACC_10: partial braking and prefill
**Partial braking** (`ANB_Teilbremsung_Freigabe`, requester `0x39932`, id 0x17) [emu: `exp_epb_executor.py acc10`; car: old test route 0000000c]:

| rule | value | code |
|---|---|---|
| longest braking | 101 cycles = **2.02 s**. A variant with 3.6 s needs bit 30 of `0x405530`, which the receive code always clears | `0x39932`: > 100 |
| blocked afterwards | until **20 s after the request has ended**; a refused request in between starts the 20 s again | `0x398c8`: 1000 cycles |
| speed | below 38 km/h; no lower limit found down to 3 km/h | `0x8e850`: 0x261 |
| speed lost in one braking | at most about 16 km/h | `0x39932`: 0xff |
| strength | up to -4.48 m/s² at 5-37 km/h; stronger requests get target 0 | curve at `0xacea0` |
| `ANB_Zielbremsung_Freigabe` alone | no braking at 13 and 25 km/h | `0x4b240` |

The car confirms it: 8 requests between 11 and 15 km/h, 3 braked for exactly 2.02 s each (13.2 -> 2.9 km/h at -2 m/s² with no other request active), 5 refused. The firmware
replayed over the whole drive gives the same 3 brakings to within 20 ms and the same 5 refusals. ESP_05 bit 30 (`ESP_Bremsruck_AWV2`) is 1 in
exactly the 101 frames of each braking and 0 in the refused requests.

**Prefill** (`AWV1_Anf_Prefill`, `0x6274c`) [emu]: from idle the pump target goes to 1500 for a moment, practically without deceleration (0.03 m/s²). While the ESP is already braking on
request the bit is ignored.

**In the logged drives** the factory radar sends ACC_10 all the time (50 per second) and the comma passes it on. In 238 000 frames (79 minutes) it never asked for braking. The only non-idle
event is the prefill bit for 1.6 s in the takeover of route 000003f8, 0.6 s after the dip at 20 km/h and with the ESP already braking; ESP_05 `ESP_Prefill_ausgeloest` stayed 0.
ACC_10 therefore has no part in the TSK_02/EPB_01 results of this document.

## 4. Response to EPB_01 while moving [car]
Fit over 66 windows, 216 s, 8 routes, 4-15 km/h, no pedals:

    decel = 0.93 * command + 0.065 - 0.29 * g*sin(pitch)     [m/s², braking negative]
    command = (wanted + 0.29*g*sin(pitch) - 0.065) / 0.93    (feedforward inverse)

| parameter | value | 5-95 % |
|---|---|---|
| gain | 0.93 | 0.91-0.96 |
| offset | 0.065 m/s² | 0.05-0.09 |
| grade leakage (0 = fully compensated) | 0.29 | 0.20-0.35 |
| delay + lag | ~0.13 s | 0.09-0.14, weakly identified |

Residual 0.10 m/s² rms. Ripple and vibration are no higher than in non-EPB driving at the same speed, and the handover at 20 km/h
averages near zero. ACC_01 carried the same request, so this is the combined engine + brake response.

## 5. The final-stop jolt [emu, car]
Every EPB_01 stop ends in a spike of about -1.75 m/s², starting at 0.9-1.2 km/h, ~0.4 s before standstill, for any command
from -0.2 to -1.0. It is the ABS applying its standstill hold:

1. `0x5d0f8` states (`0x407fba`+0xa): 0x8000 idle, 0x4000/0x2000 dynamic, 0x1000 hold, 0x0800 released. When the speed
   count `0x40407c` drops below 0x14 it enters 0x1000, leaves the arbiter and raises a hold request (`0x4077a6`).
   20 counts is 1.1-1.25 km/h, depending on whether the unit is 1/64 m/s or 1/16 km/h.
2. `0x45060` -> `0x5497c` -> level generator `0x43228`, output `0x403fa4` (type 1).
3. The requested level is **1501** = cal[+0x11e] (4704) * 0x51a >> 12, with ramp **1000** (700 once the standstill flag is
   set). The moving controller uses ~112 counts for -0.55 m/s², so 1501 is about 7 m/s² worth. It does not depend on the command.
   Exception: if the measured level is already above 938, it requests 374 first, then 1501.

Model check: ramping from 1.125 km/h until the car stops gives peak = sqrt(b² + 2*r*v0), with b the prior decel and
r = 1000/212 m/s³. Over 45 stops: predicted mean 1.80, observed 1.78 m/s². The per-second unit of the ramp is an assumption, the
per-stop correlation is only 0.12, and the predicted duration is too short (0.28 vs 0.44 s).

**It is not openpilot's stopping state.** Raising `should_stop` from 0.3 to 0.6 m/s moved the flag 0.7 s earlier (2.08 km/h); the jolt
stayed at 0.95 km/h with the same peak (-1.78, n=1; baseline n=5: -1.66..-1.91).

**It cannot be configured away.** Threshold, level factor and ramp are immediates in code. cal[+0x11e] scales only the level and is
shared with other functions; the dataset is chosen at compile time (`0x87410`); no coding or adaptation input was found on this
path (not an exhaustive search). Code and calibration are RSA-signed (`signature_analysis.md`). In a patched image the ramp
is the value to change: a quarter of it would give a peak of about 1.0 by the model.

## 6. The ~5.7 s hold limit [emu, car]
In state 0x1000 a counter (`0x407fbc`) runs while the standstill bit `0x406723` bit6 is set; `cmp #0xfa` at `0x5d310` ends the hold.

- On car: 5.76 and 5.72 s after `ESP_01` speed = 0, although braking had been requested for 4.4 and 12.6 s before that. The request
  was constant with a running counter, so the limit is internal to the ABS. `ESP_Anforderung_EPB` = 1 pulses for one frame ~0.19 s before
  release, then `ESP_Verz_EPB_aktiv` and `ESP_Status_Bremsdruck` drop.
- 250 counts at 20 ms (§3a) is 5.0 s; the remaining ~0.7 s is not explained.
- Varying the requested value does not extend it [car].
- Dropping `EPB_Freig_Verzoeg_Anf` resets the counter: 2 ticks are enough [emu]; ~0.3 s worked on car and gave holds of 19-20 s, with
  a ~0.7 m/s² step in the longitudinal sensor for ~0.25 s at each renewal.

For an indefinite hold, hand over to the parking brake (`autohold_and_standstill_handoff.md`).

## 7. Not known
- **Mode 4 / "ANB" (`0x4bf3c`).** It arms when `0x4066e0` >= 0x461. That variable is the mean wheel speed in 1/16 km/h (`0x90520` averages
  the four wheels 1:1; its floor is 2.75 and its limit 360 km/h), so the arm condition is **70 km/h**. It is not a deceleration of
  1.12 m/s² and not a low-speed brake path. No link from ACC_10 to it was found; the `anb_*` names are historical.
- The ACC_10 target-braking requester 0x18 did not engage in emulation at 13 and 25 km/h; the code asks for more than 15 km/h, a strong request and further conditions that were not seeded. `AWV2_Ruckprofil` (id 0x14) engaged briefly at 25 km/h but was not examined further.
- What causes the dip at the EPB_01 takeover (§3). It grows with the request (correlation 0.57 over 20 handovers), but nearly all strong handovers are in one drive.
- How the wheel valve commands reach the solenoids, and how well the pressure estimate matches the real pressure.
- What puts the state of `0x4059e0` to 1, the second source of `ECD_Fehler`.

## Reproduce
`emu/.venv/bin/python emu/exp_epb_executor.py` for §2-§6 (add `main`, `chain` or `shortfall_rate` to run one part); `emu/exp_arbitration.py` and `emu/exp_speedgate.py` for §3.
Struct layouts: `control_structs.md`. Drive data: routes 181, 18c, 34c, 34e, 354-356, 364 (fit), 3df, 3e0, 3e3 (threshold test).
