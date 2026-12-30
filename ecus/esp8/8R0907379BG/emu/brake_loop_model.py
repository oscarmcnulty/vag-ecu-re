"""Small model of the ESP deceleration loop (controller 0x57044), without firmware. Description: ../docs/decel_paths.md, section 3.

usage: brake_loop_model.py                       the TSK_02 -> EPB_01 handover, term by term
       brake_loop_model.py <dir> [<model dir>]   predicts logged handovers; dir = output of ../../../simos85/model/extract.py

From firmware: winner rule, gains, dead band, integrator limits, start rule. Fitted to the emulated chain: acceleration filter, brake build-up. Fitted to the car: CAR_LAG.
strength = real deceleration per unit of force / what the ESP assumes (231 counts per m/s2)."""
import sys, os
import numpy as np

LSB, K = 588, 403 / 1024 * 588                                    # counts per m/s2: acceleration, brake force
KP, KI, LEAD, RATE = {2: 193, 3: 161}, {2: 22, 3: 8}, {2: 218, 3: 437}, {2: 40., 3: 25.}


class Loop:
    def __init__(self, acc=0., rule="firmware", lag=(0., 0.)):
        """lag = build-up and release time constant in s of the real brakes against the ESP's estimate (not in the emulated chain)"""
        self.rule = rule; self.lag = lag; self.force = 0.; self.win = 0; self.epb_before = self.tsk_before = False
        self.i = self.out = self.level = 0.; self.f1 = self.meas = self.acc = acc; self.hist = [acc] * 3; self.dead = 3; self.pump = False; self.last = 0
        self.ff = self.p = self.ipart = 0.; self.start = ""

    def step(self, tsk, epb, coast=0., strength=1., meas=None):
        """one 20 ms cycle; tsk/epb = request in m/s2 or None; meas = logged acceleration instead of the simulated one"""
        self.hist = [self.acc if meas is None else meas] + self.hist[:2]
        self.f1 += (self.hist[DELAY] - self.f1) * A1; self.meas += (self.f1 - self.meas) * A2
        win, target = 0, 0.
        if epb is not None and epb < target: win, target = 3, epb
        if tsk is not None and tsk < target: win, target = 2, tsk   # must be strictly lower: equal goes to EPB_01
        self.start = ""
        if win:
            err = (self.meas - target) * LSB
            self.ff = -target * K if win == 3 else 0.               # TSK_02 has no direct part
            self.p = KP[win] * err / 1024
            if win != self.win:
                before = self.epb_before if win == 3 else self.tsk_before
                self.start = {"firmware": "level" if before else "reset", "always_reset": "reset", "carry_over": "carry"}[self.rule]
                if self.start == "reset": self.i = 0.
                elif self.start == "level": self.i = (self.level - self.ff - self.p) * 64 / KI[win]
                else: self.i = (self.out - self.ff - self.p) * 64 / KI[win]
            else:
                hold = (win == 2 and -29 < err < 130) or (err > 0 and self.out - self.level > LEAD[win])
                if not hold: self.i += err / 16
            self.ipart = KI[win] * self.i / 64
            self.out = max(0., self.ff + self.p + self.ipart)
        else: self.out = self.ff = self.p = self.ipart = self.i = 0.
        self.win, self.epb_before, self.tsk_before = win, epb is not None, tsk is not None
        if self.level < self.out:                                   # the pump builds up force, first closing the gap at the pads
            if self.level <= 0 and self.dead > 0: self.dead -= 1
            elif win == 3 and not self.pump and self.out - self.level < GAP: pass    # EPB_01: pump stands still at small demand
            else: self.pump = True; self.level = min(self.out, self.level + RATE.get(win, 20.) * (.3 + .7 * min(self.level / 200, 1)))
        else: self.pump = False; self.level += (self.out - self.level) * .6
        if self.level >= self.out or win != self.last: self.pump = False
        self.last = win
        self.force += (self.level - self.force) * .02 / ((self.lag[0] if self.level > self.force else self.lag[1]) + .02)
        self.acc += (coast - strength * self.force / K - self.acc) * .344
        return self.acc


A1, A2, DELAY, GAP = .10, .48, 0, 60
CAR_LAG = .3, .05                                                 # chosen by the fit of the TSK_02 phases, before the handover


def show(strength, lead):
    m = Loop(); o = []
    for i in range(120):
        m.step(-1.6, None if i < 70 - lead else -1.4 if i < 70 else -1.63, 0., strength); o.append((m.acc, m.ff, m.p, m.ipart, m.out, m.start))
    print(f"real brakes {strength:.2f} x assumed, EPB_01 {'weaker for %d cycle first' % lead if lead else 'stronger at once'}: start rule '{o[70][5]}'")
    for i in (69, 70, 75, 80, 90, 110): print("   %+5.2f s  decel %5.2f | direct %4d + proportional %3d + integral %4d = output %4d" % ((i - 70) * .02, *o[i][:5]))


def logs(d, md):
    sys.argv = ["x", d]; sys.path.insert(0, md)
    import long_model as L
    R = []
    for r in L.routes():
        o = L.load(r); q = L.prep(o)
        k_ = [k for k in o if k.endswith("EPB_01.EPB_Verzoeg_Anf")]
        if not k_: continue
        er = np.min([o[k] for k in k_], 0); rq = o["TSK_02.TSK_Verzoeg_Anf"]; en, ep, a, v = q["en"], q["ep"], q["a"], q["v"]
        ax = o["ESP_02.ESP_Laengsbeschl"]; drv = (o["brk"] > 0) & (o["ESP_05.ESP_Bremsdruck"] > 3); n = np.maximum(q["n"], 600)
        coast = L.force(q["D"], q["L"], v, q["g"], q["nt"], n, L.P0, q["nt"] / np.maximum(v, 1)) - L.P0["roll"] - L.P0["aero"] * v ** 2 / 1000 - 9.81 * .6 * q["ps"]
        for k in np.where(ep[1:] & ~ep[:-1])[0] + 1:
            s = k
            while s > 0 and en[s - 1] and k - s < 500: s -= 1
            if k - s < 50 or k + 50 > len(v) or drv[s:k + 50].any() or v[k] < 4: continue
            R.append(dict(r=r, t=k * .02, k=k - s, rq=np.where(en, rq, np.nan)[s:k + 50], er=np.where(ep, er, np.nan)[s:k + 50], a=a[s:k + 50], ax=ax[s:k + 50],
                          coast=coast[s:k + 50] + (a[s - 8:s] - coast[s - 8:s]).mean()))
    return R


def replay(e, strength, bias, rule):
    m = Loop(e["a"][0], rule, CAR_LAG); n = lambda x: None if np.isnan(x) else float(x)
    return np.array([m.step(n(e["rq"][j]), n(e["er"][j]), e["coast"][j] + bias, strength) for j in range(len(e["a"]))])


def change(y, k): return y[k - 10:k].mean() - y[k + 5:k + 20].mean()      # negative = braking gets weaker


def evaluate(R):
    """brake strength and coasting error are fitted for every stop on its TSK_02 phase only; the rest is prediction"""
    R = [e for e in R if abs(change(e["ax"], e["k"]) - change(e["a"], e["k"])) < .5]      # sensor and wheel speed disagree: bump
    for e in R:
        k = e["k"]
        e["g"], e["b"] = min(((g, b) for g in np.arange(.2, 1.5, .05) for b in np.arange(-.4, .41, .1)), key=lambda x: ((replay(e, *x, "firmware")[:k] - e["a"][:k]) ** 2).sum())
    k = np.array([e["k"] for e in R]); car = np.array([change(e["ax"], e["k"]) for e in R]); firm = np.array([e["rq"][e["k"] - 1] < -1.2 for e in R])
    print(f"{len(R)} handovers, {firm.sum()} firm (request below -1.2). Fitted brake strength: median {np.median([e['g'] for e in R]):.2f}, middle half {np.quantile([e['g'] for e in R], .25):.2f}-{np.quantile([e['g'] for e in R], .75):.2f}")
    T = (-10, -1, 5, 10, 15, 20, 30, 40); rel = lambda y, e: y - y[e["k"] - 10:e["k"]].mean()
    print("                                    firm  gentle  correlation  rms error 1 s after | firm stops, deceleration change against before, at " + " ".join(f"{t * .02:+.1f}" for t in T) + " s")
    line = lambda Y: " ".join(f"{np.mean([rel(y, e)[e['k'] + t - 1:e['k'] + t + 2].mean() for y, e, f in zip(Y, R, firm) if f]):+.2f}" for t in T)
    print(f"  {'car':32s} {car[firm].mean():+.2f}   {car[~firm].mean():+.2f}  {'':32s} | {line([e['ax'] for e in R])}")
    for nm, rule in (("model with the firmware's reset", "firmware"), ("model, integrator carried over", "carry_over")):
        Y = [replay(e, e["g"], e["b"], rule) for e in R]; c = np.array([change(y, q) for y, q in zip(Y, k)])
        rms = lambda m: np.sqrt(np.mean([((rel(y, e) - rel(e["a"], e))[e["k"]:] ** 2).mean() for y, e, f in zip(Y, R, m) if f]))
        print(f"  {nm:32s} {c[firm].mean():+.2f}   {c[~firm].mean():+.2f}   {np.corrcoef(c, car)[0, 1]:+.2f}   firm {rms(firm):.2f}, gentle {rms(~firm):.2f}   | {line(Y)}")
    for nm, m in (("TSK_02 for less than 1.6 s before", k < 80), ("longer", k >= 80)):
        I = [i for i in range(len(R)) if firm[i] and m[i]]; Y = [replay(R[i], R[i]["g"], R[i]["b"], "firmware") for i in I]
        f = lambda Z: " ".join(f"{np.mean([rel(z, R[i])[k[i] + t - 1:k[i] + t + 2].mean() for z, i in zip(Z, I)]):+.2f}" for t in T[2:])
        print(f"  firm, {nm} (n {len(I)}), at +0.1 to +0.8 s: car {f([R[i]['ax'] for i in I])} | model {f(Y)}")
    return R, car, firm


if __name__ == "__main__":
    if len(sys.argv) > 1: evaluate(logs(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../simos85/model")))
    else:
        for a in ((1., 0), (.6, 0), (.6, 1)): show(*a)
