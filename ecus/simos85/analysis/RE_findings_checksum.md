# Integrity of the flash image and of transfers (8R0907551F)

SIMOS 8.5, TC1796, load base `0x80000000`. All values below were recomputed from
`8R0907551F_Original.bin`. CAN frame checksums are in `../maps/can_signal_map.md`.

## Image layout

| file offset | content |
|---|---|
| `0x00000–0x1FFFF` | SBOOT — **blank in the OBD read and not in the FRF** |
| `0x20000–0x33DFF` | CBOOT (81 408 bytes) — present, identical to the FRF block |
| `0x40000–0x7FDFF` | CAL (261 632 bytes) — present, identical to the FRF block |
| `0x80000–0x1FFDFF` | ASW (1 572 352 bytes) — present, identical to the FRF block |

## Block CRC-32

Each block stores a CRC-32 over itself. Descriptor at block + `0x300`:
`{u32 0, u32 crc, u32 segment_count, {u32 start, u32 end_inclusive}…}`, little-endian.

| block | stored CRC | at | coverage |
|---|---|---|---|
| CBOOT | `0xCDAACEB6` | `0x80020304` | `0x20000–0x202FF`, `0x20900–0x33BFF` |
| CAL | `0xA92A60BC` | `0x80040304` | `0x40000–0x402FF`, `0x40400–0x7E6FF` |
| ASW | `0xEFB64C0F` | `0x80080304` | 25 segments from `0x80200` |

**Algorithm:** polynomial `0x04C11DB7`, initial value 0, most significant bit first, no reflection, no final
XOR. Routine `80030f58`, table `0x800311b0`, both in CBOOT. All three stored values reproduce. This is
**not** the zlib CRC-32.

**A calibration edit inside the covered range needs a new CRC at `0x80040304`.** `flash/prep_cal.py`
computes it. The Mode 09 CVN is a different CRC over all three blocks (`mode09_calid_cvn.md`). The three WinOLS exports were
saved without checksum correction, so the tuned files still carry the stock value.

## Block trailer (RSA)

Each block ends with `{u32 0x20, 128 bytes}`, the size of an RSA-1024 signature: CAL at `0x7FC00`, ASW at
`0x1FFC00`, CBOOT at `0x33C00` and a second one at `0x33D00`. The FR (pp. 2686–2689) describes RSA-1024
signatures with exponent 0x10001 and key 0x73 for SW components.

CBOOT hands a per-block check to SBOOT. `800294c0` calls the SBOOT entry at `0x8001401c` with an index from
the table at `0x800303f8` (CAL 0, ASW 1, CBOOT 2, block bit 0x10 4); `800295ce` polls `0x80014020`, and the
block counts as passed only if the result is 1. This is skipped when `8002cd0e` returns 1. The CRC-32 check
(`80022eba`) is separate.

SBOOT is not in the image, so what it checks is not visible. By its position it is most likely the RSA
trailer. **Assume a normal UDS download of an edited CAL with the stock trailer is rejected**, which would
leave the ECU in CBOOT until a valid CAL is written. How PCMflash handles this is not known.

## Start condition

The CBOOT main function `80021140` starts the application (`801dea38`, entry pointer at `0x80080200`) only
if `80028e76` finds ASW and CAL both valid. Otherwise it stays in the CBOOT main loop `80021214`, which
still serves UDS.

FR repro-status bits (p. 2685): #15 calibration checksum correct, #11 ECU software, #31 all.

## Other checksum routines

| routine | table | parameters | used for |
|---|---|---|---|
| `crc32_reflected` `801dc544` | `0x8009083c` | zlib CRC-32 | small RAM records and data identifiers in the ASW |
| `crc16_table` `800a59f0` | `0x800808ec` | poly 0xA001, init 0xABCD | 0x1e00-byte RAM blocks in the ASW (`801d1ebe` and siblings) |
| `checksum8_table` `800a5a18` | `0x80080aec` | poly 0x2F, init/xorout 0xFF | no caller |

The CRC-16 blocks belong to code in the ASW, not to the CBOOT download that a tester uses
(`flash_protocol.md`).
