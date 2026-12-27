# CAN frames of the engine ECU (8R0907551F)

Which periodic frames the engine receives and transmits, how each was identified, and how frame
integrity is checked. What the ACC frames do is in `acc_flow.md`.

## Identifying a frame: the MLB checksum seed

Byte 0 is a checksum, the low nibble of byte 1 a counter. The XOR of all eight bytes equals a seed:

`seed = (id >> 8) ^ (id & 0xff)` — 0x109→0x08, 0x10D→0x0C, 0x106→0x07, 0x10C→0x0D, 0x10E→0x0F.
ESP_01 (0x100) and ESP_02 (0x101) deviate from the rule and use 0xAB / 0xAA.

The CAN IDs are not in the code: decoders and packers address mailboxes through HAL handles, and the
handle→ID configuration has not been decoded. A frame is therefore identified by its seed plus its field
layout. Seeds are not unique across the ID space, so a seed alone is only a candidate.

## Received frames

`80108cc4` polls the mailboxes and passes each new frame to its decoder.

| handle | decoder | seed | frame |
|---|---|---|---|
| 0x240 | `801383e8` | 0x08 | ACC_01 (0x109) |
| 0x8a0 | `801383fc` | 0x0C | ACC_05 (0x10D) |
| 0x600 | `80106db8` | 0x07 | ESP_05 (0x106) |
| 0x2e0 | `80106d10` | 0xAB | ESP_01 (0x100) |
| 0x460 | `80106d48` | 0xAA | ESP_02 (0x101) |
| 0x480 | `80106d80` | 0x02 | ESP_03 (0x103), by seed only |
| not recorded | `801383d4` | 0x0A | LS_01 (0x10B), cruise lever |

The same function also polls handles 0x400, 0x320, 0x7a0, 0x9c0, 0xa20, 0x4e0 and 0xb60; those frames are
not identified.

## Transmitted frames

| packer | handle | seed / frame |
|---|---|---|
| `801064f0` | — | Motor_01 (0x080) |
| `80137084` | 0x5c0 | Motor_02 (0x081) |
| `801066f4` | 0x5a0 | Motor_03 (0x105) |
| `801378bc` | 0x660 | TSK_01 (0x10A) |
| `80137a00` | 0x680 | TSK_02 (0x10C) — `TSK_Verzoeg_Anf`, `TSK_Status_GRA_ACC_01` |
| `80137c0c` | 0x860 | TSK_03 (0x312) |
| `80137d0c` | 0x840 | TSK_04 (0x10E) — `TSK_Status_GRA_ACC_02` = `d000b28d` |
| `80137f2c` | 0x8c0 | TSK_05 (0x111) |
| `801375e0` | 0x8e0 | Motor_10 (0x114) |
| `801372d4` | 0x580 | seed 0x0D, probably Motor_05 (0x30E) |
| `8018a6c8` | — | Motor_Code_01 (0x047) |

The handle values are not CAN IDs: 0x5c0 is the Motor_02 mailbox, not a frame 0x5C0.

## Integrity checks on received frames

The engine checks checksum and counter itself, twice:

1. **In the decoder.** A frame with a wrong XOR or a bad counter is discarded and its signals keep the
   last value.
2. **In the EGAS level-2 monitor `8009cf94`.** It works on a separate raw copy of the frame
   (`b060`–`b067` for ACC_01 or ACC_05, selected by `0x800456eb`) and debounces its own checksum and
   counter errors (`0x800456d1` = 6 cycles, `0x8004566c` = 12 cycles).

ESP_05, Getriebe_01/02/03 and LS_01 have equivalent checks. Anything that injects ACC_01 must therefore
send a correct checksum and a running counter.

The CRC-8 routine `0x800a5a18` (poly 0x2F, the CRC used on 0x9F, 0x117 and 0x126) has no caller in this
image.

## ISO-TP channels

`com_process_ipdu` (`800af8bc`) and `800afcd2` are ISO-TP state machines: they decode the PCI nibble,
first-frame length and sequence number. The six channels are configured at `0x800906fc`, with runtime state
at `0xc0002798` (0x14 bytes each). The stubs `801d2950`–`801d2974` only call them with a channel number.
They carry no periodic signals.

The table at `0x80082f18` (104 records, keys 0x105–0x17f with 0x10000 flags) is an internal object table,
referenced only from a list of similar records at `0x80083260`. It is not a CAN acceptance filter.
