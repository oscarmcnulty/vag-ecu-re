# Emulation findings (Unicorn ARM BE32) — 8R0907379BG

A function-level Unicorn harness (`emu/harness.py`) that maps flash+RAM+stack, auto-detects
ARM vs Thumb per entry, logs RAM writes and unmapped (MMIO) accesses, and calls any function
with args. Experiments in `emu/exp_*.py`. Setup: `python3 -m venv emu/.venv && emu/.venv/bin/pip
install unicorn capstone`.

## VALIDATED empirically (ground truth, not inference)
1. **Harness sanity** (`exp` in harness): `ecd_emergency_pressure` (0x9c788, Thumb) copies the ANB
   request value at 0x407c0a into all 6 setpoints 0x403d94[0..5]. PASS.
2. **Arbitration = MAX-wins, type ≡ mode** (`exp_arbitration.py`):
   - single type-4 (ANB) request 0x1000 → `ecd_mode`=**4**, primary_max=0x1000
   - type2=0x0800 vs type4=0x1500 → mode=**4** (larger wins); reversed → mode=**2**
   - single type-1 → mode=1. Exactly matches the static model.
3. **Full brake path** (`exp_fullpath.py`): type-4 request 0x1000 → `decel_ctrl_top` → `ecd_mode`=4
   → `ecd_state_machine` → **all 6 setpoints = 0x1000 (flat)**. Confirms that mode 4 gives flat setpoints.
4. **Calibration init** (`exp_calib.py`): `variant_cfg_select` (0x872cc) populates the calib
   pointers (0x40081c…) into flash calib blocks — per-variant at **0xb0510 / 0xb0bc4 / 0xb1278 /
   0xb192c** for codes 6/10/0x10/0x11. These are flash addresses (subtract 0x8014 for the `.bin`, see `RE_findings.md`); this
   car uses 0x11, fixed at compile time.

5. **CAN brake requests** (`exp_epb_executor.py`, correct flash base): EPB_01 and TSK_02 from received value to arbiter winner, the
   15 km/h cut-off of TSK_02, the standstill-hold level, the hold limit, the pump speed map
   and the whole chain in closed loop up to the estimated brake force. Results in `decel_paths.md`.

## Limits
- `Emu` loads the image at 0, so code that dereferences flash pointers reads the wrong bytes. Use `EmuTrue` for calibration or tables.
- The bootloader and the start values of the RAM are not in the image. A full start-up cannot be emulated, so peripherals are not covered. Values that only the start-up sets read 0:
  the lengths of the two TSK_02 gain curves (`0x403a8c`, `0x403a98`) must be seeded with 9, or the TSK_02 controller gets wrong gains.
