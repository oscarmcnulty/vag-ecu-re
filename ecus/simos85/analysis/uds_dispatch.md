# UDS services of the application (8R0907551F)

The application (ASW) and the bootloader (CBOOT) each have their own UDS server. This file covers the
application, which answers in the default and extended sessions. The programming session runs in CBOOT, see
`flash_protocol.md`.

## Service table

`0x80085e58`, 23 records of 12 bytes: key `{attributes, SID}`, handler, pointer to a sub-table.

| SID | service | attr | handler |
|---|---|---|---|
| 0x10 | DiagnosticSessionControl | 0x31 | `8011ef88` |
| 0x11 | ECUReset | 0x30 | `80122580` |
| 0x19 | ReadDTCInformation | 0x70 | `801227ec` |
| 0x22 | ReadDataByIdentifier | 0x70 | `801229b4` |
| 0x23 | ReadMemoryByAddress | 0x30 | none |
| 0x27 | SecurityAccess | 0x30 | sub-table `0x80085e38` |
| 0x28 | CommunicationControl | 0x31 | `80123a28` |
| 0x2E | WriteDataByIdentifier | 0x30 | sub-table `0x80085e4c` |
| 0x2F | InputOutputControl | 0x30 | none |
| 0x31 | RoutineControl | 0x30 | none |
| 0x34, 0x36 | RequestDownload, TransferData | 0x30 | none |
| 0x37 | RequestTransferExit | 0x30 | `8011efcc` |
| 0x3E | TesterPresent | 0x71 | not decoded |
| 0x85 | ControlDTCSetting | 0x31 | sub-table `0x80085e40` |
| 0x01–0x0A | OBD modes | 0x30/0x70 | `80123a28` |

- 0x23 is listed without a handler. 0x35 and 0x3D are not listed.
- "None" means the handler field is zero. 0x31, 0x34 and 0x36 are implemented in CBOOT.
- How a received request reaches this table has not been traced. `80024f66` is the CBOOT dispatcher and
  does not use it.

## SecurityAccess (0x27)

The sub-table lists `8012272c`, `80122758`, `80123074`, `80123660`, `80123828` and `801238c8`. None of them
computes a seed or compares a key. `80122758` sets `d000ad76` when the vehicle conditions hold (speed 0,
engine state, enable bytes `0x80043f7d`, `0x80043e40`, `0x80043e88`) and otherwise returns NRC 0x22.
`80123074` and `80123660` start and stop routines 0x203, 0x210, 0x311, 0x315, 0x317 and 0x32E. The
seed/key check for programming is in CBOOT.

## Data identifiers

`801229b4` and the reader `801dbd84` serve a fixed list. No identifier takes an address or a length.

| DID | bytes | content |
|---|---|---|
| 0x2E0 | 4 | CRC over a RAM word |
| 0x2ED | 8 | RAM values and the calibration byte `0x80040500` |
| 0x2EE | 10 | status flags |
| 0x2EF | 6 | calibration status |
| 0x2F9 | 5 | CRC over a 0x28-byte RAM block |
| 0x2FF | 15 | RAM values and calibration ID words `0x80043f8b` |
| 0x2E1, 0x2E2, 0x310, 0x319, 0x444B, 0x600, 0x927, 0x937 | | coding and adaptation |
| 0xF198, 0xF19E, 0xF1A2, 0xF1F0, 0xF1F1 | | workshop code, ODX file and version, programming data |

The part number and software IDs come from the block at `0x80040000`.

## Similar-looking code that is not UDS

`800aa922`, `800b3e6e` and `800b3f40` drive GPTA timer channels and injection timing. `800a2c54` indexes a
2-D calibration table.
