#!/usr/bin/env python3
"""CAN brake requests on the ESP8, run through the real firmware code (docs/decel_paths.md).

  received frame -> unpack 0x6b00 -> scale (0x41c4 EPB_01, 0x525c TSK_02/ACC_10) -> condition 0x2c554
  -> requester (0x5d0f8 EPB_01, 0x44ae4 TSK_02) -> lowest-target arbiter 0x457c0 -> controller 0x57044
  -> double buffer 0x64ce4 -> 0x88a88/0x7f4ec/0x9b7b4 -> ECD 0x633fc
  standstill: 0x5d0f8 -> 0x45060 -> 0x5497c -> hold level generator 0x43228
Seeded by hand (not produced by emulated code): mode bytes, vehicle accel and speeds, standstill flags, applied and
measured brake level. So this shows routing, logic and requested levels, not on-car timing or pressure.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import EmuTrue, SHIFT, STACK_BASE, STACK_SIZE
from unicorn import UC_HOOK_CODE, UcError
from unicorn.arm_const import *

BASES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "analysis", "ram_bases.csv")
LSB = 0x1c3c / 256 / 0.048          # internal counts per m/s^2
S = 0x407fba                        # EPB state struct


def frame(decel, enable=1, cnt=5):
    b = bytearray(8)
    b[1] = cnt | (0x80 if enable else 0)
    b[2] = round((decel + 7.968) / 0.048)
    return b


class Rig:
    def __init__(self):
        e = self.e = EmuTrue()
        for l in open(BASES):
            if l.startswith("0x"):
                a, v = l.split(",")[:2]
                e.wr(int(a, 16), int(v, 16))
        e.wr(0x405cb0, 0x10, 1)     # EPB function mode = active
        e.wr(0x403dd0 + 0x49, 0x20, 1)  # accel quality >= 0xf
        for i in range(7):
            e.wr(0x405dcd + i, 0x10, 1)
        e.wr(0x403a04, 0x1000, 2)
        self.motion(kph=10, accel=0.0)

    def motion(self, kph, accel):
        e = self.e
        for a in (0x4022a2, 0x402482):
            e.wr(a, int(kph * 8), 2)
        e.wr(0x40407c, int(kph * 8), 2)
        e.wr(0x406723, 0x40 if kph == 0 else 0, 1)
        e.wr(0x403dd0, int(accel * LSB) & 0xffff, 2)

    def snippet(self, a, b, regs):
        """run a..b of a larger function; the DTC-report veneer 0xa2428 is skipped"""
        uc = self.e.uc
        uc.reg_write(UC_ARM_REG_SP, STACK_BASE + STACK_SIZE - 0x400)
        for r, v in regs.items():
            uc.reg_write(r, v)

        def skip(uc, addr, size, ud):
            if addr == 0xa2428 + SHIFT:
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        h = uc.hook_add(UC_HOOK_CODE, skip)
        try:
            uc.emu_start((a + SHIFT) | 1, b + SHIFT, count=5000)
        finally:
            uc.hook_del(h)
        assert uc.reg_read(UC_ARM_REG_PC) & ~1 == b + SHIFT, hex(uc.reg_read(UC_ARM_REG_PC))

    def rx(self, fr):
        e = self.e
        e.uc.mem_write(0x405f7c + 0x13, bytes(fr))
        sp = STACK_BASE + STACK_SIZE - 0x400
        e.wr(sp + 0x15c, 0x405f7c)
        e.wr(sp + 0x148, 0x404084)
        self.snippet(0x7e32, 0x7f52, {UC_ARM_REG_R0: 0xb2278, UC_ARM_REG_R4: 0xb2274})
        self.snippet(0x4602, 0x4638, {})

    def run(self, *fns):
        for f in fns:
            r = self.e.call(f, maxinsn=2_000_000)
            if r[0] != "OK" or self.e.uc.reg_read(UC_ARM_REG_PC) != 0xfffffff0:
                raise RuntimeError(f"{f:#x}: {r} pc={self.e.uc.reg_read(UC_ARM_REG_PC):#x}")

    def tick(self, fr=None):
        if fr is not None:
            self.rx(fr)
        self.run(0x2c554, 0x5d0f8, 0x457c0, 0x57044, 0x64ce4)

    def execute(self, kph, substate=None, n=40):
        """arbitrate + run the ECD state machine n times (long enough to expire the 15 km/h debounce)"""
        e = self.e
        self.run(0x88a88, 0x7f4ec, 0x9b7b4)
        if substate is not None:
            e.wr(0x403e2a, substate, 2)
        e.wr(0x403a40, 200, 2)          # comfort source above the gate's >=5 guard
        for v in (45, kph):             # the gate arms at >= 40 km/h, so arm first, then slow down
            self.motion(v, 0.0)
            e.wr(0x403a04, 0x1000, 2)   # after 0x64ce4, which overwrites it
            for a, x in ((0x403a7c, 100), (0x403a7e, 0), (0x403a84, 0x90 if v == 45 else 0)):
                e.wr(a, x, 2)
            for _ in range(n):
                self.run(0x633fc)
        p = e.rd(0x403a14 + 8)
        return dict(mode=e.rd(0x405aba, 1), sub=e.rd(0x403e2a, 2), avail=bool(e.rd(0x403da9, 1) & 0x40), setp=[e.rds(p + 2 * i) for i in range(6)])

    def speed(self, kph):
        """fresh speeds in each variable's own unit: 1/16 km/h (mean wheel speed), 1/8 km/h (axles)"""
        for a in (0x4066e0, 0x40138a, 0x401f72, 0x40197e, 0x400d96): self.e.wr(a, int(kph * 16), 2)
        for a in (0x4022a2, 0x402482): self.e.wr(a, int(kph * 8), 2)

    state = property(lambda s: s.e.rd(S + 0xa, 2) & 0xf800)


def main():
    print("[1] frame -> signal -> EPB state machine")
    for name, fr in [("-1.0 m/s2, enable", frame(-1.0)), ("-1.0, enable=0", frame(-1.0, 0)),
                     ("control: 0xff in bytes 0,3,5 only", bytes([255, 0, 166, 255, 0, 255, 0, 0]))]:
        r = Rig(); r.tick(frame(0, 0)); r.tick(fr); r.tick(fr); e = r.e
        print(f"  {name:36s} raw={e.rd(0x405e79,1):3d} en={e.rd(0x405e78,1)} 0x40550c={e.rds(0x40550c):6d}"
              f" ({e.rds(0x40550c)/LSB:+.3f} m/s2) state={r.state:#06x} winner={e.rd(0x403e20,2)} target={e.rds(0x403ddc)}")

    print("[2] linearity: EPB byte -> arbiter target (one LSB steps)")
    out = []
    for raw in range(130, 167):
        r = Rig(); f = frame(-1.0); f[2] = raw
        r.tick(frame(0, 0)); r.tick(f); r.tick(f)
        out.append((raw, r.e.rd(0x403e20, 2), r.e.rds(0x403ddc)))
    print("  ", out[::6], "steps", sorted({b[2] - a[2] for a, b in zip(out, out[1:]) if a[1] == b[1] == 3}))

    print("[3] controller output with constant accel error (ticks 1..60) at 10 km/h")
    for d in (-0.3, -0.6, -1.0, -2.0):
        r = Rig(); r.tick(frame(0, 0)); tr = []
        for _ in range(60):
            r.tick(frame(d)); tr.append(r.e.rds(0x403a76))
        print(f"  target {d:+.1f} accel 0: out@1,2,5,10,20,40,60 = {[tr[i-1] for i in (1,2,5,10,20,40,60)]}")

    print("[3b] same target -1.0, measured accel varied: controller output @1,2,20,60")
    for acc in (0.0, -0.5, -1.0, -1.5):
        r = Rig(); r.motion(10, acc); r.tick(frame(0, 0)); tr = []
        for _ in range(60):
            r.tick(frame(-1.0)); tr.append(r.e.rds(0x403a76))
        print(f"  accel {acc:+.1f}: {[tr[i-1] for i in (1,2,20,60)]}")

    print("[4] ECD branch vs speed; identical state, only the winner id differs (3=EPB, 2=comfort)")
    for sub in (3, 2):
        for kph in (30, 10):
            r = Rig(); r.motion(kph, 0.0); r.tick(frame(0, 0))
            for _ in range(5): r.tick(frame(-1.0))
            print(f"  {kph:2d} km/h", r.execute(kph, sub))

    print("[5] standstill hold counter and reset")
    r = Rig(); r.tick(frame(0, 0))
    for _ in range(5): r.tick(frame(-0.53))
    r.motion(0, 0.0); seq = []; last = None
    for i in range(1, 700):
        r.tick(frame(-0.53, cnt=i & 15))
        if r.state != last: seq.append((i, hex(r.state), r.e.rd(S + 2, 2))); last = r.state
        if len(seq) > 7: break
    print("  held constant  (tick, state, counter):", seq)
    for gap in (1, 2, 3):
        r = Rig(); r.tick(frame(0, 0))
        for _ in range(5): r.tick(frame(-0.53))
        r.motion(0, 0.0)
        for i in range(200): r.tick(frame(-0.53))
        a = r.e.rd(S + 2, 2); st = []
        for _ in range(gap): r.tick(frame(-0.53, 0)); st.append(hex(r.state))
        for _ in range(4): r.tick(frame(-0.53)); st.append(hex(r.state))
        print(f"  enable low for {gap} tick(s): counter {a} -> {r.e.rd(S+2,2)}, states {st}")
    r = Rig(); r.tick(frame(0, 0))
    for _ in range(5): r.tick(frame(-0.53))
    r.motion(0, 0.0)
    for _ in range(300): r.tick(frame(-0.53))
    a = hex(r.state)
    for _ in range(2): r.tick(frame(-0.53, 0))
    for _ in range(2): r.tick(frame(-0.53))
    print(f"  after expiry {a}: enable low 2 ticks, then high -> {r.state:#x}, counter {r.e.rd(S+2,2)}")

    requests_vs_speed()
    tsk02_below_15()
    esp05_feedback()
    hold_level()
    pump_map()


def requests_vs_speed():
    print("[6] -1.0 m/s2 requested, slowing from 40 km/h: arbiter winner id and target (5898 = nobody)")
    for kind in ("TSK_02", "EPB_01"):
        r = Rig(); e = r.e; e.wr(0x405cae, 0x10, 1); r.rx(frame(0, 0)); out = []
        for i, k in enumerate((40, 40, 20, 15.1, 14.9, 10, 5)):
            r.speed(k)
            if i and kind == "EPB_01": r.rx(frame(-1.0))
            if i and kind == "TSK_02":            # values as 0x525c writes them
                e.wr(0x408a7a, -593 & 0xffff, 2); e.wr(0x408a7d, 1, 1); e.wr(0x408a7c, 1, 1)
            for _ in range(40): r.run(0x2c554, 0x44ae4, 0x5d0f8, 0x457c0)
            if i: out.append((k, e.rd(0x403e20, 2), e.rds(0x403ddc)))
        print(f"  {kind}: {out}")


def tsk02_below_15():
    """TSK_02 requests below 15 km/h: arbiter winner and every diagnosis event reported"""
    print("[6b] TSK_02 request and reported events (0 = no winner, 2 = TSK_02, 3 = EPB_01)")
    def go(speeds, req, epb=None):
        r = Rig(); e = r.e; e.wr(0x405cae, 0x10, 1); r.rx(frame(0, 0)); ev = set(); win = []
        def hook(uc, addr, size, ud):
            if addr in (0x8473e + SHIFT, 0xa2428 + SHIFT) and uc.reg_read(UC_ARM_REG_R1):
                ev.add(hex(uc.reg_read(UC_ARM_REG_R0)))
        h = e.uc.hook_add(UC_HOOK_CODE, hook)
        for k in speeds:
            r.speed(k)
            if epb is not None: r.rx(frame(epb))
            e.wr(0x408a7a, int(req * LSB) & 0xffff, 2); e.wr(0x408a7d, 1, 1); e.wr(0x408a7c, 1, 1)
            for _ in range(60): r.run(0x2c554, 0x44ae4, 0x5d0f8, 0x457c0, 0x57044, 0x64ce4)
            win.append((k, e.rd(0x403e20, 2)))
        e.uc.hook_del(h)
        return win, sorted(ev)
    print("  starts at 10 km/h  ", go((10, 5, 1), -1.0))
    print("  slows, then back up", go((20, 14.9, 5, 14.9, 15.2), -1.0))
    print("  with EPB_01        ", go((20, 14.9, 5), -1.0, -1.0))
    print("  strength at 10 km/h", [(q, go((10, 10), q)[1]) for q in (-3.0, -3.4, -3.6)])


def esp05_feedback():
    """The feedback bits of ESP_05, built by the packer code itself (0x201e-0x24e2)"""
    print("[6c] ESP_05 feedback: (Verz_TSK_aktiv, Konsistenz_TSK, ECD_Fehler, ECD_nicht_verfuegbar)")
    def pack(e):
        obj, sp = 0x40f000, 0x40ef00
        e.wr(0x408aa0, e.rd(0x4039f4, 1) >> 4 & 1, 1)       # copy made by 0x47bd0
        e.wr(0x407320, e.rd(0x408400, 1) >> 4 & 1, 1)       # copy made by 0x327c4
        ctx = e.uc.context_save()
        for i in range(8): e.wr(obj + 8 + i, 0, 1)
        e.wr(sp + 0xa0, 0x4059e0, 4); e.uc.reg_write(UC_ARM_REG_SP, sp)
        for a, b in ((0x2030, 0x20a8), (0x2176, 0x21d6), (0x23a8, 0x23c4)):
            e.uc.reg_write(UC_ARM_REG_R2, obj); e.uc.reg_write(UC_ARM_REG_R3, 0x404344)
            e.uc.emu_start((a + SHIFT) | 1, b + SHIFT, count=400)
        e.uc.context_restore(ctx)
        b3, b4 = e.rd(obj + 0xb, 1), e.rd(obj + 0xc, 1)
        return b3 >> 3 & 1, b3 >> 5 & 1, b4 & 1, b4 >> 1 & 1
    def go(steps):
        r = Rig(); e = r.e; e.wr(0x405cae, 0x10, 1); r.rx(frame(0, 0)); out = []
        for k, q in steps:
            r.speed(k); e.wr(0x408a7a, int(q * LSB) & 0xffff, 2); e.wr(0x408a7d, 1 if q else 0, 1); e.wr(0x408a7c, 1, 1)
            for _ in range(60): r.run(0x2c554, 0x44ae4, 0x5d0f8, 0x457c0, 0x57044, 0x64ce4)
            out.append((k, q, pack(e)))
        return out
    print("  slows, then back up", go(((20, -1.0), (14.9, -1.0), (5, -1.0), (15.2, -1.0))))
    print("  strong request     ", go(((20, -3.0), (20, -3.6))))
    for ev in (0x160, 0x161, 0x162, 0x163, 0x164, 0x165, 0x166, 0x1a7):
        r = Rig(); e = r.e; e.wr(0x408400, 0, 1); e.wr(0x404084 + 2 * ev, 1, 1); print(f"  event {ev:#x} failed:", pack(e))


def hold_level():
    """Standstill-hold entry; task order from 0x9d16c."""
    def run(cmd, level=0, still=0, count=19, n=80):
        r = Rig(); e = r.e
        def speed(c):
            for a in (0x4022a2, 0x402482, 0x40407c): e.wr(a, c, 2)
        speed(60); e.wr(0x405cc0, 0x10, 1); e.wr(0x403dd0, int(cmd * LSB) & 0xffff, 2); r.tick(frame(0, 0))
        def step():
            e.wr(0x403df0, level, 2); e.wr(0x4039cc, 0x8000 if still else 0, 2)
            r.rx(frame(cmd))
            r.run(0x2c554, 0x5d0f8, 0x457c0, 0x57044, 0x45060, 0x658c8, 0x5497c, 0x43228, 0x64ce4)
            return e.rds(0x403a76), e.rds(0x403fa4), e.rd(0x407740, 1), e.rds(0x403e24)
        for _ in range(60):
            y = step(); e.wr(0x405abc, max(y[0], 0), 2)
        moving = y[0]; speed(count); out = []
        for _ in range(n):
            y = step(); out.append(y)
            if y[1] > 0: e.wr(0x405abc, y[1], 2)
        return moving, out, r.state
    print("[7] standstill hold: requested level")
    e = Rig().e; e.call(0x872cc, (0x11,)); cal = e.rd(0x40081c)
    print(f"  dataset 0x11 at {cal:#x}, cal[+0x11e] = {e.rds(cal + 0x11e)}")
    for c in (20, 19):
        print(f"  speed count {c}: state {run(-0.55, count=c, n=3)[2]:#x}")
    for c in (-0.1, -0.2, -0.55, -1.0, -1.5):
        m, o, _ = run(c)
        print(f"  cmd {c:5}: moving level {m:4d} -> hold level {o[0][1]} (tick 80: {o[-1][1]}), phase {o[0][2]:#x}, ramp {o[0][3]}")
    for l in (120, 930, 945, 1480):
        o = run(-0.55, l)[1]; print(f"  measured level {l:4d} at entry: hold level {o[0][1]}, tick 80 {o[-1][1]}, phase {o[0][2]:#x}")
    o = run(-0.55, 120, 1)[1]; print(f"  standstill flag already set: ramp {o[0][3]}, level {o[0][1]}")



def pump_map():
    """Pump speed target from the profile, looked up by the firmware (0x42730), against the fluid demand of a brake circuit."""
    print("[8] pump speed target against fluid demand 0/200/400/800/1200/2000 (speed flag set)")
    for name, sub, outs in (("TSK_02", 2, (0, 700, 1500)), ("EPB_01", 3, (0, 1500))):
        for out in outs:
            r = Rig(); e = r.e; assert e.call(0xa10d0, thumb=True)[0] == "OK"; r.motion(30, 0.0)
            for a, v, n in ((0x405aba, 2, 1), (0x403e2a, sub, 2), (0x403da9, 0x40, 1), (0x403a7c, out, 2), (0x403a7e, 0, 2),
                            (0x403a40, 200, 2), (0x403a04, 0x1000, 2), (0x403a84, 0x90, 2)): e.wr(a, v, n)
            r.run(0x633fc); e.wr(0x405fcc, 0x403a14, 4); sp = []
            for x in (0, 200, 400, 800, 1200, 2000):
                e.wr(0x4021d0 + 0xd2, x, 2); res = e.call(0x42730, (0x4021d0,), thumb=False); assert res[0] == "OK", res; sp.append(res[1])
            print(f"  {name} controller output {out:4d}: {sp}  pulse period/minimum on {[e.rd(0x403a14 + k, 1) for k in (0x10, 0x11, 0x12)]}")


if __name__ == "__main__":
    main()
