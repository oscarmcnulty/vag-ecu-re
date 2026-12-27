# Reading the flash of Simos 8.5

**The flash cannot be read over OBD with any known method.** Tuning tools offer a "virtual read": they
read the identification over UDS and supply a matching stock file. A real read needs the bench.

## What is missing from the OBD image

Only SBOOT (`0x00000–0x1FFFF`). CBOOT, CAL and ASW are in the image and match the FRF blocks byte for byte
(`RE_findings_checksum.md`).

## Possible ways to read

| way | state on this ECU |
|---|---|
| UDS 0x23 / 0x35 | 0x23 has no handler in the application table; neither service exists in CBOOT (`uds_dispatch.md`, `flash_protocol.md`) |
| UDS 0x22 | fixed identifiers only |
| CCP / XCP | no command handler found in the decompiled code |
| own code that reads flash | would have to be programmed into the ASW, which carries an RSA-sized trailer; how CBOOT checks it is open |
| SBOOT over boot pins (bench) | public work exists for TC1796 / Simos 8, described by its authors as partial |

The bench route enters SBOOT through a timed signal on two pins at reset, obtains the flash passwords and
then uses the CAN bootstrap loader. It is the only known source of the SBOOT code.

## Sources

[bri3d/Simos18_SBOOT](https://github.com/bri3d/Simos18_SBOOT) ·
[bri3d/TC1791_CAN_BSL](https://github.com/bri3d/TC1791_CAN_BSL) ·
[bri3d/VW_Flash](https://github.com/bri3d/VW_Flash) ·
[fastboatster/Simos8_SBOOT](https://github.com/fastboatster/Simos8_SBOOT) ·
[fastboatster/TC1796_CAN_BSL](https://github.com/fastboatster/TC1796_CAN_BSL) ·
[Pcmflash module 57](https://remaptools.com/instruction-pcm-m57/)
