# The −3.0 / +2.0 m/s² limits on ACC_01

Two separate things happen at −3.0 m/s²: the engine **limits** the request, and a diagnosis **latches a
fault** (status 3, ACC unavailable) when the command itself reaches the limit. The same pair exists at
+2.0 m/s². Names are explained in `acc_flow.md`.

**Usable command range: −2.995 to +2.000 m/s²**, a limit on what is sent on CAN. A command of exactly
−3.000 latches.

## The limit (`8013c5d4`)

| curve | address | axis | values |
|---|---|---|---|
| minimum, ACC coded | `0x8005b728` | filtered vehicle speed `7ce8`, `0x8005a4f4` | 5 × `0x7237` (−3.000), last cell `0x8000` at 655 km/h |
| minimum, GRA coded | `0x8005b71c` | `0x8005a4c4` | 6 × `0x7237` |
| minimum, follow-to-stop | `0x8005b734` | | all zero, unused |
| maximum | `0x8005b700` | `0x8005abf4` | 6 × `0x8931` (+2.000) |

The request is limited to this range (`c00010b2`, `c00010e4`), rate-limited, and turned into drive torque or
a brake request. The limits do not depend on speed in the driving range. The TSK_02 packer has a wider fixed
limit of [−3.984, +2.112].

## The latch: diagnoses 286 and 287

`8013c5d4:513-535` compares the **raw ACC_01 value** with the same curves, converted to CAN units:

```
low  = trunc((−3529 − margin_lo) · 10000 / 58823)      violation if raw − 0x5a4 < low
high = trunc(( 2353 + margin_hi) · 10000 / 58823)      violation if raw − 0x5a4 > high
```

−3529 counts are −599.94 steps of 0.005 m/s², which truncates to −599. A command of −3.000 is −600 and
therefore counts as below the limit; −2.995 does not. On the upper side the bound is +400, so +2.000 is
accepted and +2.005 is not.

| cal | value | meaning |
|---|---|---|
| `0x80043068` | `0x8000` = 0 | margin below the lower limit |
| `0x80043066` | `0x8001` = 1 count | margin above the upper limit |
| `0x800437a4`, `0x800437a5` | 1, `0xFF` | set and heal debounce, lower |
| `0x800437a2`, `0x800437a3` | 1, `0xFF` | set and heal debounce, upper |

The violation flag (`a580`/`a581`) must be present in two consecutive cycles. The result (`aabe`/`aabf`)
sets fault word bit `0x20` and the state machine goes to state 3 in the next cycle (`acc_flow.md` §7). A
heal debounce of `0xFF` means the diagnosis never heals, so ACC stays unavailable until the module is reset,
whatever is sent afterwards. The comparison runs only while ACC is regulating.

**Emulated** (`../ghidra_scripts/EmuAccPath.java latch`), command held for the given number of cycles and
then returned to 0:

| command | cycles | result |
|---|---|---|
| −2.995 | 3 | no reaction |
| −3.000 | 1 | violation, no fault |
| −3.000 | 3 | fault in the 2nd cycle, status 3 in the 3rd, still latched 60 cycles later |
| +2.000 | 3 | no reaction |
| +2.005 | 1 | violation, no fault |
| +2.005 | 3 | latches like −3.000 |

**On the car** (route `00000178`, segment 40): in the 55 s before the fault the lowest command was
−2.930 until 87 ms before it; five consecutive frames of −3.000 followed and TSK_02 went to status 3. No
frame in the segment had a checksum or counter error, and ESP_05 showed no change. Five recorded faults
between 51 and 116 km/h all happened at −3.000. This fits a 20 ms cycle.

## Not part of this

- **`800c553c` with `0x80043514/12/10`** is a plausibility check on the engine-speed gradient, not on
  deceleration. Changing it has no effect here.
- **`0x80079982/80`** (−0.82/+1.64) limit the unexplained part of the measured acceleration in the
  mass and road-load estimator `801e6df0`. They do not limit engine braking.
- **The torque monitor `8009c0b4`** checks the brake request against −3.50 m/s² (`0x800455a6`) only when the
  car is GRA coded. With ACC coding there is no level-2 check of the brake request.

## FR names

`AC_MIN_CRU` / `AC_MAX_CRU` fit diagnoses 286 and 287 (their debounce times would be `C_T_ERR_AC_MIN_CRU_H/L`
and `C_T_ERR_AC_MAX_CRU_H/L`). This is matched by function, not proven by an address. The limit curves are
`IP_AC_SP_MIN_CRU` and `IP_AC_SP_MIN_DCC`.
