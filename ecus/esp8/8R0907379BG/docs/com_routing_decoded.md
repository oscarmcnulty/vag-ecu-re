# CAN reception: from mailbox to signal bytes — 8R0907379BG

How a received frame becomes individual signal values. The brake messages are followed further in `decel_paths.md`; the full list of
IDs is in `can_message_inventory.md` and `CAN_MAILBOX_INVENTORY.md`.

## Generated receive code (vehicle CAN: EPB_01, TSK_02, ACC_10 and others)
These messages use fixed RAM addresses throughout and need no runtime table.

1. **Mailbox table**, `.bin` offset `0xaea30` (flash pointer `0xb6a44`), 62 records of 0x18 bytes:
   `{id << 18, mask bit, mailbox register, handler, controller register, config}`. It is indexed by mailbox number. Handler words are
   flash addresses: EPB_01 has 0x126bb, i.e. offset `0xa6a6`; ACC_10 has 0x12701, offset `0xa6ec`.
2. **Handlers** copy the frame into a shadow buffer: TSK_02 `0x405f54`, ACC_10 `0x405f68`, EPB_01 `0x405f7c` (frame at +0x13).
   Mailbox status bytes start at `0x406cd0`, 4 per mailbox.
3. **Unpacking** (`0x6b00`, `0x81b0`): one signal per byte or halfword in `0x405e5a..`. A block is marked valid (bit 5) only when the
   frame is long enough.
4. **Decoding** (`0x41c4`, `0x525c`, `0x3458`): if the message is healthy, signals are scaled and copied to the application. "Healthy" means
   no mailbox error, no global bus fault (`0x40800a`), and no active reception event for that message in `0x404084 + 2*event`.

Decoded and matched against the DBC:

| block | message | event numbers |
|---|---|---|
| `0x405e6f..74` | TSK_02 (0x10C) | 0x160-0x163 |
| `0x405e76..7f` | EPB_01 (0x104) | not traced |
| `0x405e88..94` | ACC_10 (0x117) | 0xb5-0xb8 |

Blocks `0x405e81..86`, `0x405e95..` and later belong to other received messages that have not been matched.

## Table-driven messages
A second set of messages goes through a generic layer:
- Signal tables at `.bin` offsets `0xb038c` (53 records, `{0x01000000, signal id, length, flags, RAM buffer, callback}`) and `0xb06f0` (34 records);
  extracted in `decode/com_signal_table.txt`.
- Most other buffers are assigned at start-up through an object table at `0x40a1a8`. It is built in RAM by interpreting flash
  configuration (`com_init_objtable.md`). There is no initialised copy in flash, and running the start-up code in emulation fails because it
  returns to bootloader code (`bx sp`) that is not in this image (`emu/exp_boot_svc.py`).
- Helpers: `0x49e80` swaps 16-bit bytes, `0x49e64` is memset, `0x4a48c` is a bounds check.

None of the three brake messages depends on this layer.
