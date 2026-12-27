#!/usr/bin/env python3
# ESP8 8R0907379BG -- where the four typed decel sources of the second arbitration are written.
# Static check of the source table in docs/decel_paths.md section 3.
#
# Run: python3 decode/four_channel_source_verify.py   (from the ecu dir)
import struct, os, bisect
HERE = os.path.dirname(__file__)
FW = os.path.join(HERE, "..", "firmware", "8R0907379BG_0030.bin")
d = open(FW, "rb").read(); n = len(d)
u32 = lambda o: struct.unpack('>I', d[o:o+4])[0]

def findall(v):
    b = struct.pack('>I', v); r = []; i = d.find(b)
    while i != -1: r.append(i); i = d.find(b, i+1)
    return r

CODE_HI = 0xa2000
def cls(o): return 'code' if o < CODE_HI else 'dataset'

_FNS = sorted(int(x[:-2], 16) for x in
              os.listdir(os.path.join(HERE, "..", "analysis", "decompiles_r")) if x.endswith(".c"))
DBUF = 0x64ce4  # com_decel_double_buffer -- its own literal pool reads the staging ptrs
def containing_fn(o):
    i = bisect.bisect_right(_FNS, o) - 1
    return _FNS[i] if i >= 0 else None

# ---- decel source RAM addresses (from docs/decel_paths.md, CODE-VERIFIED) ----
SRC = {
  'type1  decel_src_type1'   : 0x403fac,
  'type2  decel_src_comfort' : 0x403a40,
  'type4  decel_src_type4'   : 0x407bb4,
  'type5  decel_src_type5'   : 0x403d76,
}

print("# 4 decel-channel source bindings -- static verification\n")
print("## 1. Where each decel-source buffer is referenced (all refs are pipeline/producer code)")
for name, a in SRC.items():
    refs = findall(a)
    print(f"  {name} @ {a:#x}: " + ", ".join(f"{hex(o)}({cls(o)})" for o in refs))

# ---- com_decel_double_buffer (0x64ce4) stages all 4 channels ----
# The double-buffer copies each channel's CURRENT snapshot from a STAGING address. The
# per-channel {current <- staging,len} pairs live in the shared literal pool 0x65018..0x65094.
print("\n## 2. com_decel_double_buffer staging map (current <- staging) for the 4 channels")
DB = {  # (current_ptr_slot, staging_ptr_slot, len) taken from the 0x64ce4 body
  'type1': (0x65058, 0x6505c, 8),   # 0x403fac <- 0x403fa4
  'type2': (0x65018, 0x6501c, 16),  # 0x403a7c <- 0x403a6c  (0x403a80/86 within)
  'type4': (0x65040, 0x65044, 8),   # 0x407bb4 <- 0x407bac
  'type5': (0x65090, 0x65094, 8),   # 0x403d76 <- 0x403d6e
}
for ch,(cs,ss,ln) in DB.items():
    cur, stg = u32(cs), u32(ss)
    # functions (other than the double-buffer itself) whose literal pool references the staging addr
    prod = sorted({containing_fn(o) for o in findall(stg) if o < CODE_HI})
    prod = [f for f in prod if f is not None and f not in (DBUF, 0x64fb8)]  # exclude the double-buffer machinery
    note = ("producer fn(s): " + ", ".join(hex(f) for f in prod)) if prod \
           else "NO producer -> only the double-buffer reads it => channel INACTIVE"
    print(f"  {ch}: current {cur:#x} <- staging {stg:#x} (len {ln})   {note}")

print("\nSee docs/decel_paths.md.")
