# UDS flash protocol (8R0907551F)

How the ECU is reprogrammed over CAN, read from the CBOOT code and checked against the ODX container
(`frf_extract/`). Request ID 0x7E0, response 0x7E8. The programming session is served by **CBOOT**, which
is present in the image at `0x80020000`. Integrity fields: `RE_findings_checksum.md`.

> **`flash/flash_simos85.py` does not match this protocol; do not use it on a car.** It sends
> dataFormatIdentifier 0xAA with an LZSS-compressed payload. CBOOT rejects that with NRC 0x31, and the
> request comes after the erase, so the block would already be empty.

## Service table

CBOOT has its own table at `0x80030a50`, 12 bytes per record `{handler, sub-table, SID, attributes}`:

| SID | handler | SID | handler |
|---|---|---|---|
| 0x10 | `80029a7e` | 0x31 | `8002b90a` |
| 0x11 | `80029daa` | 0x34 | `8002bf40` |
| 0x22 | `80029ec0` | 0x36 | `8002c080` |
| 0x27 | `8002ad92` | 0x37 | `8002c18e` |
| 0x28 | `8002b760` | 0x3E | `8002c1dc` |
| 0x2E | `8002b826` | 0x85 | `8002c208` |

`80024f66` looks up the SID and `8002c3c4` checks session and security. There is no 0x23, 0x35 or 0x3D.

## Blocks

| id | block | address | length |
|---|---|---|---|
| 1 | CBOOT | staged at `0xa0040000` | `0x13e00` |
| 2 | ASW | `0x80080000` | `0x17fe00` |
| 3 | CAL | `0xa0040000` | `0x3fe00` |

Address from `8002c4fa`, length from `8002c518`. Block 1 is written into the CAL area first, so programming
CBOOT overwrites the calibration.

## Security access

Level 0x11/0x12. The key routine `8002b268` interprets the SA2 script at `0x800309e8`, identical to the one
in the ODX: `6805824A1068…0181494C`. A second script at `0x80030a10` is used when `c03fe608 == 0x5a27`.
`flash/sa2.py` implements the same instruction set. Routines 0xFF00, 0x0202 and 0xFF01 return NRC 0x33
without access.

## Sequence and checks

| step | request | what CBOOT checks |
|---|---|---|
| preconditions | `31 01 0203` | extended session |
| session | `10 02` | — |
| security | `27 11` / `27 12` | SA2 key |
| erase | `31 01 FF00 01 <id>` | id 1–3; per-block counter in `c03fc118/128/138` must be below its limit |
| download | `34 01 41 <id> <len32>` | length must equal the block length exactly, otherwise NRC 0x31 |
| data | `36 <seq> …` | sequence number; at most 0xFFD bytes per request |
| exit | `37` | all bytes received |
| check | `31 01 0202 01 <id> 00 04 00000000` | the four value bytes must be zero, otherwise the result is "failed" |
| dependencies | `31 01 FF01` | ASW and CAL valid |
| reset | `11 01` | — |

The erase counter is stored: every erase of a block increases it, and at the limit CBOOT refuses further
erases of that block. The limit values have not been read from an ECU.

## Payload encoding

**Rolling XOR, no compression.** `8002c05e` XORs each byte with the low byte of its target address, so for
these blocks byte `i` is XORed with `i & 0xFF`. CBOOT counts received bytes against the full block length
and contains no decompression step in this path. The low nibble of the dataFormatIdentifier must be 1.

The ODX agrees: `ENCRYPT-COMPRESS-METHOD` is `01`, and its raw data XORed with the byte index equals the
plain CBOOT, ASW and CAL blocks over their full length.

If `8002cd0e` returns 1 and `c03fe608 != 0xa5cf`, CBOOT expects nibble 0 and plain data instead. When that
state applies has not been traced.

## Consequences

- A whole block is always erased and rewritten. There is no partial calibration write.
- ASW and CBOOT are programmable over OBD, not only CAL. Their acceptance depends on the checks in
  `RE_findings_checksum.md`.
- An interrupted download leaves the ECU in CBOOT, which still answers UDS.

## Flash code inside the application

The ASW contains a second flash driver, started by `801d371c` with the descriptor at `0x800826c0`. Its
segments are CAL (`0xa0040000`, 256 KB) and the data flash (`0xafe00000`, `0xafe10000`). The transfer
command must carry the constant `0x35CA6553`, and data passes through the buffer at `0xc03fd3d0`. What
starts it is not known; it is not the path a tester uses for programming.

| address | function |
|---|---|
| `801f13b8` | driver init |
| `801f1598` / `801f3b5e` | write dispatch (range check within the segment) / transfer to the buffer |
| `801f39b4` / `801f249e` | program page |
| `801f14e0` / `801f3fb8` / `801f2224` | erase dispatch / all sectors of a segment / one sector |
| `801f1704` / `801f1cf0` | blank check / verify |

The CBOOT geometry table at `0x80030254` lists CBOOT, CAL, the three ASW banks and the data flash.
