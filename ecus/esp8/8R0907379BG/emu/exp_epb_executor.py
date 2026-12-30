#!/usr/bin/env python3
"""CAN brake requests on the ESP8, run through the real firmware code (docs/decel_paths.md).

  received frame -> unpack 0x6b00 -> scale (0x41c4 EPB_01, 0x525c TSK_02/ACC_10) -> condition 0x2c554
  -> requester (0x5d0f8 EPB_01, 0x44ae4 TSK_02) -> lowest-target arbiter 0x457c0 -> controller 0x57044
  -> double buffer 0x64ce4 -> 0x88a88/0x7f4ec/0x9b7b4 -> ECD 0x633fc
  standstill: 0x5d0f8 -> 0x45060 -> 0x5497c -> hold level generator 0x43228
  chain: arbiter output -> axle split -> wheel pressure -> valves/pump -> volume estimator -> measured brake level
Seeded by hand (not produced by emulated code): mode bytes, vehicle accel and speeds, standstill flags. Sections 1-8
also seed the brake level; section 9 lets the firmware estimate it and measure the acceleration (0x1194c).
usage: exp_epb_executor.py [main] [chain] [shortfall_rate] [acc10] [handover]     (default: all)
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
        # length of the two TSK_02 gain curves: comes from the start-up RAM image, which the .sgo lacks.
        # The axis at 0xad180 (flash address) has 9 points. With 0 the gain lookup returns garbage.
        for a in (0x403a8c, 0x403a98):
            e.wr(a, 9, 2)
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


WHEELS, CIRCUITS = (0x400830, 0x401418, 0x401a0c, 0x400e24), (0x4021d0, 0x4023b0)
FAST = (0xa23ec, 0x8e6d0, 0xa1e88, 0xa1a50, 0xa2284, 0xa0694, 0xa194c, 0xa25a4, 0xa06a8, 0xa18fc, 0xa22d4, 0xa22e8, 0x8e7fa)
K = 231                             # brake force counts per m/s^2


class Chain(Rig):
    """Request to brake force, with the hand-over between tasks done by the cycle manager (0x8e6d0/0x8e7fa): 4 fast
    ticks and 2 estimator runs per controller run. FAST is the part of task 0x21bac that the brake path needs.
    Not from firmware: tick 5 ms, pump motor (40 ms lag), run-mode requests of the system monitor ("normal"), vehicle."""
    def __init__(self, kph):
        super().__init__()
        e = self.e; self.kph = kph; self.rpm = self.force = self.acc = 0.
        self.vw = kph                   # wheel speed the firmware differentiates; kph (speed gates) stays fixed
        assert e.call(0x872cc, (0x11,))[0] == "OK"; e.call(0xa10d0, thumb=True)
        e.wr(0x405cae, 0x10, 1); self.rx(frame(0, 0))
        for a, v in ((0x400804, 8), (0x400805, 4), (0x400806, 2)): e.wr(a, v, 1)

    def seed(self):
        e = self.e; self.speed(self.kph); e.wr(0x40407c, int(self.kph * 8), 2)
        for a, n in ((0x405d1b, 0x15), (0x405c89, 7), (0x405dcc, 0x10), (0x405dff, 6)): e.uc.mem_write(a, b"\x10" * n)
        e.wr(0x405df2, 0, 2); e.wr(0x405df4, 0x40, 1); e.wr(0x4060b8, e.rd(0x4060b8) | 0x10000)
        e.wr(0x407fe6, 10, 1); e.wr(0x407fe8, min(255, int(self.rpm / 36.95)), 1)      # pump voltage

    def measure(self):
        """firmware 0x1194c: acceleration 0x403dd0 from the wheel speed, brake level 0x403df0 from the wheel estimates"""
        e = self.e; e.wr(0x406694, int(self.vw * 2**17)); assert e.call(0x1194c, maxinsn=400_000)[0] == "OK"
        self.seed(); e.writes.clear()   # it also derives the speed 0x40407c, from wheel inputs that are not seeded

    def cycle(self, tsk=None, epb=None, plant=None):
        """one controller period; plant(force) -> vehicle acceleration, called after every fast tick"""
        e = self.e
        for i in range(4):
            self.seed()
            for f in FAST:
                self.run(f)
                if f == 0x8e6d0: self.seed()    # it copies the run-mode requests
            self.rpm += (max(0, e.rds(0x4060e4)) - self.rpm) * .1175
            if i == 0:
                self.seed(); self.measure(); self.rx(frame(epb or 0, epb is not None))
                e.wr(0x408a7a, int((tsk or 0) * LSB) & 0xffff, 2); e.wr(0x408a7d, tsk is not None, 1); e.wr(0x408a7c, 1, 1)
                self.run(0x2c554, 0x44ae4, 0x5d0f8, 0x457c0, 0x57044, 0xa0ddc)
            if i in (0, 2): self.seed(); self.run(0xa1c98, 0xa0276)
            self.force = sum(e.rds(w + 0x5aa) for w in WHEELS) * 577 / 1024
            self.acc = plant(self.force); self.vw += self.acc * 3.6 * .005


def vehicle():
    a = [0.]
    def f(force): a[0] += (-force / K - a[0]) * .1; return a[0]      # 50 ms lag
    return f


def _step(a):
    ch, q = a; c = Chain(18.); v = vehicle(); o = []; m = []
    for _ in range(100): c.cycle(**{ch: q}, plant=v); o.append(c.acc); m.append(c.e.rds(0x403dd0) / LSB)
    t = next((20 * (i + 1) for i, a in enumerate(o) if a < .5 * q), None); g = c.e.rds; w = WHEELS[0]
    return (f"  {ch} {q:+.1f}: half after {t} ms, at 0.2/0.4/0.8/1.5/2.0 s {[round(o[i], 2) for i in (9, 19, 39, 74, 99)]}, strongest {min(o):.2f},"
            f" ESP's own measurement at 0.4/0.8 s {m[19]:.2f} {m[39]:.2f}, end: output {g(0x403a76)}, wheel target/estimate {g(w + 0x322)}/{g(w + 0x364)}")


def _takeover(a):
    q, gap, kph = a; c = Chain(kph); v = vehicle(); o = []; h = []      # kph (speed gates) stays fixed
    for i in range(110):
        c.cycle(*((q, None) if i < 70 else (None, None) if i < 70 + gap else (None, q)), v); o.append(c.acc)
        h.append((c.e.rd(0x4021d0 + 0xce, 1), c.e.rds(0x4060e4)))
    return (f"  TSK_02 -> EPB_01 at {q}, {kph} km/h, gap {20 * gap} ms: before {o[69]:.2f}, weakest after {max(o[70:]):.2f}, 0.2/0.4/0.8 s after"
            f" {o[79]:.2f} {o[89]:.2f} {o[109]:.2f}; circuit mode/pump target before {h[69]}, 40 ms after {h[72]}")


def chain():
    print("[9] closed loop at 18 km/h: request -> controller -> wheel pressure -> pump -> estimator -> vehicle (no engine)")
    from multiprocessing import Pool
    with Pool(min(6, os.cpu_count() or 1)) as p:
        a = p.map_async(_step, [(ch, q) for ch in ("tsk", "epb") for q in (-0.5, -1.0, -2.0)], 1)
        b = p.map_async(_takeover, [(-0.6, 0, 22), (-1.2, 0, 22), (-2.4, 0, 22), (-2.4, 5, 22), (-1.6, 0, 16), (-1.6, 0, 20), (-1.6, 0, 40)], 1)
        print("\n".join(a.get() + b.get()))


def shortfall_rate():
    print("[10] change of the controller output in m/s^3 for a constant shortfall (positive = brakes too little)")
    for ch in ("tsk", "epb"):
        r = []
        for d in (-.4, -.2, -.1, .1, .22, .23, .4, 1.):
            c = Chain(18.); e = c.e; o = []
            for k in range(60):
                c.seed(); e.wr(0x403dd0, int((-1. if k < 25 else -2. + d) * LSB) & 0xffff, 2)
                c.rx(frame(-2. if ch == "epb" else 0, ch == "epb"))
                e.wr(0x408a7a, int((-2. if ch == "tsk" else 0) * LSB) & 0xffff, 2); e.wr(0x408a7d, ch == "tsk", 1); e.wr(0x408a7c, 1, 1)
                c.run(0x2c554, 0x44ae4, 0x5d0f8, 0x457c0, 0x57044); x = e.rds(0x403a76); e.wr(0x403df0, x, 2); c.run(0x64ce4); o.append(x)
            r.append((d, round((o[-1] - o[-21]) / .4 / K, 2)))
        print(f"  {ch}: {r}")


def frame10(decel, teil=1, ziel=0, prefill=0):
    return (round((decel + 20.016) / .024) << 29 | teil << 28 | ziel << 39 | prefill << 16).to_bytes(8, "little")


class Acc10(Rig):
    """ACC_10 (0x117) through receive code and requesters, in the order of the 20 ms task 0x9d16c"""
    def __init__(self, kph):
        super().__init__()
        for a in (0x405cae, 0x405ca2, 0x405ca8): self.e.wr(a, 0x10, 1)
        self.rx(frame(0, 0)); self.go(kph, frame10(0, 0))
        for _ in range(400): self.go(kph)               # 0x66478 needs 350 cycles after start

    def go(self, kph, fr=None):
        e = self.e; e.writes.clear(); self.speed(kph); e.wr(0x40407c, int(kph * 8), 2)
        if fr is not None:
            e.uc.mem_write(0x405f68 + 0x13, fr); e.wr(STACK_BASE + STACK_SIZE - 0x400 + 0x148, 0x404084)
            self.snippet(0x8302, 0x846e, {UC_ARM_REG_R6: 0x405f68 + 0x12, UC_ARM_REG_R0: 0xb2034, UC_ARM_REG_R4: 0xb2030})
            self.snippet(0x556e, 0x55f8, {})
        self.run(0x2c554, 0x8e850, 0x2fbfc, 0x39932, 0x4b240, 0x66478, 0x8e8ca, 0x44ae4, 0x5d0f8, 0x457c0, 0x57044, 0x64ce4)
        return e.rd(0x403e20, 2), e.rds(0x403ddc) / LSB

    def would_accept(self, kph, fr):
        m = bytes(self.e.uc.mem_read(0x400000, 0x10000)); w, t = self.go(kph, fr); self.e.uc.mem_write(0x400000, m)
        return w == 0x17 and t < -.1        # a request that is too strong wins with target 0


def _acc10(job):
    k, a = job
    if k == "duration":
        r = Acc10(a); o = [r.go(a, frame10(-2.) if i == 0 else None) for i in range(150)]
        return f"  -2.0 m/s2 at {a} km/h: winner ids {sorted({x[0] for x in o})}, braked {sum(x[0] == 0x17 for x in o)} cycles, target {o[5][1]:.2f}"
    if k == "drop":
        r = Acc10(37.); v = 37.
        for i in range(101):
            if r.go(v, frame10(-4.) if i == 0 else None)[0] != 0x17: break
            v -= .35
        return f"  -4.0 from 37 km/h, losing 17.5 km/h per s: stopped after {i} cycles at {v + .35:.1f} km/h"
    if k == "limit":
        r = Acc10(13); lo, hi = -9., -1.
        while hi - lo > .03:
            q = (lo + hi) / 2; lo, hi = (lo, q) if r.would_accept(13, frame10(q)) else (q, hi)
        return f"  strongest accepted request {hi:.2f} m/s2 (at 13 km/h)"
    if k == "bits":
        r = Acc10(13); return f"  accepted: only Teilbremsung {r.would_accept(13, frame10(-2., 1, 0))}, only Zielbremsung {r.would_accept(13, frame10(-2., 0, 1))}, both {r.would_accept(13, frame10(-2., 1, 1))}"
    r = Acc10(13)
    for i in range(a): r.go(13, frame10(-2.) if i == 0 else None)
    for n in range(1300):
        r.go(13, frame10(0, 0) if n == 0 else None)
        if n % 10 == 9 and r.would_accept(13, frame10(-2.)): break
    return f"  request held {a} cycles, then released: accepted again after {(n + 1) / 50:.1f} s"


def acc10():
    print("[11] ACC_10 partial braking (arbiter id 0x17 = 23), 20 ms cycles")
    from multiprocessing import Pool
    with Pool(min(8, os.cpu_count() or 1)) as p:
        print("\n".join(p.map(_acc10, [("duration", k) for k in (5, 13, 25, 37.5, 38.5)] + [(k, 0) for k in ("drop", "limit", "bits")] + [("gap", 50), ("gap", 400)], 1)))
    for ch, q in ((None, 0), ("epb", -1.5)):
        c = Chain(18.); v = vehicle(); e = c.e; run, seed, on, seen = c.run, c.seed, [0], []
        c.seed = lambda: (seed(), e.wr(0x405ca0, 0x10, 1))
        def with_prefill(*f):
            if f[0] == 0x2c554: e.wr(0x408a8b, on[0], 1); f = (0x2c554, 0x6274c) + f[1:]
            run(*f)
        c.run = with_prefill
        for i in range(60): on[0] = i >= 40; c.cycle(**({ch: q} if ch else {}), plant=v); seen.append(e.rds(0x4060e4))
        print(f"  prefill bit from cycle 40 while {'braking' if ch else 'idle'}: wheel requests {e.uc.mem_read(0x407c10, 4).hex()}, pump target before/after {seen[39]}/{max(seen[40:])}, deceleration {c.acc:.2f}")


def _handover(a):
    strength, lead = a; c = Chain(20.); c.vw = 25.; e = c.e; acc = [0.]; o = []
    def plant(f): acc[0] += (-strength * f / K - acc[0]) * .1; return acc[0]
    for i in range(110):
        c.cycle(-1.6, None if i < 65 - lead else -1.4 if i < 65 else -1.63, plant); o.append((acc[0], e.rds(0x403a76), e.rds(0x403a64)))
        if i == 65: flags = e.rd(0x403ba6, 1) & 0x10, e.rd(0x403ba3, 1) & 0x40
    return (f"  real brakes {strength:.2f} x assumed, EPB_01 {'weaker than TSK_02 for %d cycle(s) first' % lead if lead else 'stronger at once':40s}: "
            f"{o[64][0]:.2f} -> 0.1/0.3/0.8 s {o[70][0]:.2f} {o[80][0]:.2f} {o[105][0]:.2f} m/s2, output {o[64][1]} -> {o[65][1]}, integral part {o[64][2]} -> {o[65][2]},"
            f" {'reset' if flags[0] else ''}{'start from present level' if flags[1] else ''}")


def handover():
    print("[12] TSK_02 -> EPB_01 at -1.6 m/s2 when the real brakes are weaker or stronger than the ESP assumes")
    from multiprocessing import Pool
    with Pool(min(6, os.cpu_count() or 1)) as p: print("\n".join(p.map(_handover, [(.6, 0), (.75, 0), (1., 0), (1.25, 0), (.75, 1), (1.25, 1)], 1)))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        for n in sys.argv[1:]: globals()[n]()
    else:
        main(); chain(); shortfall_rate(); acc10(); handover()
