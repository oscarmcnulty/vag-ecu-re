# Simos 8.5 calibration flasher (our own)

The car will be flashed with a **Scanmatik SM2 and PCMflash**, not with this tool. `prep_cal.py` remains useful to
check the block CRC of the file.

> **Do not use on a car yet.** `flash_simos85.py` sends dataFormatIdentifier 0xAA with an LZSS payload.
> The ECU's CBOOT accepts only a rolling-XOR payload without compression (identifier 0x01) and rejects
> the request after the block has been erased. See `../analysis/flash_protocol.md`.

Flash a modified **calibration** to the Continental Simos 8.5 (Audi Q5 3.0T,
8R0907551F) over UDS. Built entirely from this repo's reverse engineering — see
`../analysis/flash_protocol.md` for the derivation and firmware citations. It does
**not** import or copy bri3d/VW_Flash; the seed→key is our own `sa2.py`.

Scope: calibration block (id 3) only.

## Pipeline
```
edit full image ─▶ prep_cal.py ─▶ CAL_block3.bin + block_crc32.txt ─▶ flash_simos85.py
```
```bash
# 1. prep: extract CAL block + block CRC-32 (self-tests the CVN vs stock)
python3 prep_cal.py my_tuned_full_flash.bin --stock ../firmware/8R0907551F_Original.bin --out out/

# 2. inspect the plan (dry run — default, writes nothing to the car)
python3 flash_simos85.py out/CAL_block3.bin out/block_crc32.txt

# 3. flash for real (battery charger on, engine off)
python3 flash_simos85.py out/CAL_block3.bin out/block_crc32.txt --flash --transport isotp --channel can0

# SA2 seed→key, standalone
python3 sa2.py DEADBEEF
```

## Files
| file | role |
|---|---|
| `sa2.py` | our SA2 bytecode disassembler + seed→key interpreter |
| `prep_cal.py` | extract CAL block, block CRC-32, self-tested CVN rewrite |
| `flash_simos85.py` | UDS state machine (isotp / panda transports), dry-run by default |

Transports: `--transport isotp` (SocketCAN + `can-isotp`) or `--transport panda`
(comma panda). Both are thin `Transport` shims; wire in your own if needed.

Open before use on a car: the payload encoding above, whether CBOOT accepts an edited CAL block with an
unchanged trailer (`../analysis/RE_findings_checksum.md`), and the limit of the erase counter.
