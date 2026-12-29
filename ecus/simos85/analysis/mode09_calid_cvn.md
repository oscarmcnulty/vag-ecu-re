# Legislated OBD-II Mode 09 (CALID / CVN) — the smog-inspection read path

How a generic OBD-II / smog scan tool reads the **calibration identity** from this ECU, and —
the tamper-relevant part — how the **CVN** is produced. This is the SAE J1979 / ISO 15031
"Mode 09 Vehicle Information" path, entirely separate from VW's manufacturer UDS DIDs. All
addresses read from the committed `firmware/8R0907551F_Original.bin`.

## The request
A California BAR / OBD-II inspection uses the **generic** protocol, not VAG diagnostics:
- CAN ISO-15765-4, functional **`0x7DF`** (broadcast) or physical **`0x7E0`** → response **`0x7E8`**
  (config blocks `0x80082a70` and `0x8002fe24`; VW manufacturer PDUs `0x70a/0x719/0x71a` are a
  *different* path).
- Service **`0x09`**, InfoType **`0x02`** VIN, **`0x04`** CALID, **`0x06`** CVN.

## The dispatch chain (confirmed)
UDS service table `0x80085e58` → service dispatcher `80123a28` → **mode**
dispatcher `FUN_801ba9c8` → **Mode 09 handler `FUN_801ba514`** → InfoType table `0x8008DEF0` →
leaf handler.

- SID table `0x80085e58`, record `@0x80085ee4` = `{attr 0x70, SID 0x09, handler 0x80123a28}` —
  Mode 09 is a legislated, unauthenticated service.
- `FUN_801ba9c8` branches on the OBD **mode** byte (`0x01→801bb17c … 0x09→801ba514 … 0x0a`),
  each gated by the supported-mode bitmap `DAT_d000728c` (mode 9 = bit `0x100`).
- `FUN_801ba514` writes the response SID `0x09 + 0x40 = **0x49**` (the J1979 positive-response
  tell), then for each requested InfoType searches the **8-byte-record table at `0x8008DEF0`**
  (`{InfoType, fn_ptr@+4}`, 6 entries) and calls the leaf `(*fn)(out, &len)`:

| InfoType | meaning | leaf |
|---|---|---|
| `0x00` | supported-InfoType bitmap | `FUN_801ba658` |
| `0x02` | VIN | `FUN_801ba6a4` |
| **`0x04`** | **CALID** | **`FUN_801ba6b4`** |
| **`0x06`** | **CVN** | **`FUN_801ba764`** |
| `0x08` | in-use performance tracking | `FUN_801ba7f8` |
| `0x0a` | ECU name | `FUN_801ba830` |

> Note (easy to misread): `FUN_801ba9c8` is the **mode** dispatcher, not an InfoType
> dispatcher, and the `*pcVar4 == 0x04` branch in `80123a28` is **Mode 04 (ClearDTC)**, not
> CALID InfoType 04. The CALID/CVN selection is the separate `0x8008DEF0` table above.

## CALID (InfoType 0x04) — `FUN_801ba6b4`
Emits `count` + N×16-byte CALID blocks, one per set bit of the SW-component mask
`bRam8008ded4` (a **read-only flash constant `0x2d`** @`0x8008ded4`). With `0x2d`, `count = 1`
and the single 16-byte block is built by **`FUN_801bd36c`** from **SWID flash fields**: bytes
0–7 from the part-number region `0x80040060…`, bytes 8–11 from `0x80040080…`, bytes 12–15 from
four state getters (`FUN_801b60d8/611c/60fc/6158`, ASCII flag bytes).

- **The Mode 09 CALID is this *synthesized* string, not the clean `"S8500L2000000"`.** The
  `"111S8500L2000000"` array (3×16 @`0x80040020/30/40`) is the internal **calibration self-ID
  label**, read by `FUN_801b4a18`/`801b49d0` for software matching at init — never reached by the
  Mode 09 leaf. (Two other block builders, `FUN_801bd238`=`" TEST CBOOT NAME"` /
  `FUN_801bd330`=`"  TEST SPEC NAME"`, are placeholders whose mask bits are off.)

## CVN (InfoType 0x06)
`FUN_801ba764` emits `count` + 4-byte CVN(s) big-endian from the RAM cells `DAT_d00069c8…dc`, one per set
component bit (`0x2d` → the single combined word `DAT_d00069c8`). The values are not computed on request:
`FUN_801ba2e4` copies them through `80022e50` from the CBOOT result array at `0xC03FC1F8`.

The CRC runs in the background in CBOOT: `800297ea` → `80030f58`. It is polynomial `0x04C11DB7`, initial
value 0, not reflected, no final XOR — **not** the zlib CRC-32.

**The CVN is one CRC over CBOOT, ASW and CAL together**, not the CAL block CRC. `0x8008deec` = 0x100 selects
component 8 of the CBOOT table at `0x8003067c` (28-byte records), whose descriptor at `0x80020900` lists:
`0x80020000–0x80020300`, `0x80020900–0x80033BFF`, `0x80080000–0x800802FF`, `0x80080800–0x801EBBFF`,
`0xA0040700–0xA007E6FF` (inclusive). It has no stored reference.

| image | CVN |
|---|---|
| original (0007) | `E0BA67D7`, equal to the value PCMflash reads from the car |
| original + ACC edit A | `14C33972` |
| the same file after PCMflash 1.2.0 (module 57) wrote it | `5DBE63C3`, read from the car |
| original plus edit A and the TSK_02 packer edit (edit C, `../maps/low_speed_floors.md`), computed | `9FF88C94` |
| the same file after PCMflash wrote it | `D685D625`, read from the car |
| Stage1 / Stage2 as exported | `448DEB11` / `ED09C7E9` |

PCMflash erased and wrote four areas, not only CAL, and the result differs from the file inside the CVN range. No
single-byte change explains the difference, so what the tool alters is not known. The CVN therefore does not
confirm the edit after a PCMflash write.

`FUN_801ba49c` compares the separate block CRCs with their stored references (`RE_findings_checksum.md`). On a mismatch it sets `d000b46d` and
the CVN is withheld.

A calibration change therefore changes the CVN if the stored reference is updated, and withholds it if it is
not. Either way the change is visible to an inspection that compares CALID and CVN with certified values.

## Key addresses
Mode 09 `FUN_801ba514`; InfoType table `0x8008DEF0`; CALID `FUN_801ba6b4` → `FUN_801bd36c`, mask
`0x8008ded4` = 0x2d; CVN `FUN_801ba764` → `FUN_801ba2e4` → `80022e50`; CRC `800297ea` → `80030f58` (table
`0x800311b0`); comparison `FUN_801ba49c`; CAN configuration `0x80082a70`, `0x8002fe24`.

**PCMflash adds a constant difference.** Computed XOR read is `497D5AB1` for both files. The CRC is linear (initial value 0), so
PCMflash changes the same bits each time and the rest of the file is written as given. The expected CVN on the car after a
PCMflash write is therefore the computed one XOR `497D5AB1`. Which bits it changes is not known.
