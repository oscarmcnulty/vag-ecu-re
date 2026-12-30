"""Small model of the ESP deceleration loop (controller 0x57044), without firmware. Description: ../docs/decel_paths.md, section 3.

usage: brake_loop_model.py                       the TSK_02 -> EPB_01 handover, term by term
       brake_loop_model.py <dir> [<model dir>]   predicts logged handovers; dir = output of ../../../simos85/model/extract.py

From firmware: winner rule, gains, dead band, integrator limits, start rule. Fitted to the emulated chain: acceleration filter, brake build-up.
strength = real deceleration per unit of force / what the ESP assumes (231 counts per m/s2)."""
import sys, os
import numpy as np

LSB, K = 588, 403 / 1024 * 588                                    # counts per m/s2: acceleration, brake force
KP, KI, LEAD, RATE = {2: 193, 3: 161}, {2: 22, 3: 8}, {2: 218, 3: 437}, {2: 40., 3: 25.}


class Loop:
    def __init__(self, acc=0., rule="firmware"):
        self.rule = rule; self.win = 0; self.epb_before = self.tsk_before = False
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
        self.acc += (coast - strength * self.level / K - self.acc) * .344
        return self.acc


A1, A2, DELAY, GAP = .10, .48, 0, 60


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
    m = Loop(e["a"][0], rule); n = lambda x: None if np.isnan(x) else float(x)
    return np.array([m.step(n(e["rq"][j]), n(e["er"][j]), e["coast"][j] + bias, strength) for j in range(len(e["a"]))])


def change(y, k): return y[k - 10:k].mean() - y[k + 5:k + 20].mean()      # negative = braking gets weaker


def evaluate(R):
    """One brake strength for all stops, taken from the OTHER firm stops after their switch (EPB_01's direct part anchors the level there).
    It cannot be taken from the TSK_02 phase: that integrator reaches the target with any strength. Only the coasting error comes from the stop's own TSK_02 phase."""
    R = [e for e in R if abs(change(e["ax"], e["k"]) - change(e["a"], e["k"])) < .5]      # sensor and wheel speed disagree: bump
    k = np.array([e["k"] for e in R]); firm = np.array([e["rq"][e["k"] - 1] < -1.2 for e in R]); G = np.arange(.4, 1.11, .05); T = (-10, -1, 5, 10, 15, 20, 30, 40)
    rel = lambda y, e: y - y[e["k"] - 10:e["k"]].mean(); two = lambda y, e: np.array([rel(y, e)[e["k"] + a:e["k"] + b].mean() for a, b in ((5, 20), (25, 45))])
    car = np.array([two(e["ax"], e) for e in R]); line = lambda Y, m: " ".join(f"{np.mean([rel(Y[i], R[i])[k[i] + t - 1:k[i] + t + 2].mean() for i in np.where(m)[0]]):+.2f}" for t in T)
    print(f"{len(R)} handovers, {firm.sum()} firm (request below -1.2). Change of the acceleration 0.1-0.4 / 0.5-0.9 s after the switch (+ = brakes less), rms error in the first second")
    print(f"  {'car':30s} firm {car[firm].mean(0).round(2)}, gentle {car[~firm].mean(0).round(2)} | firm at " + " ".join(f"{t * .02:+.1f}" for t in T) + f" s: {line([e['ax'] for e in R], firm)}")
    for nm, rule in (("model with the firmware's reset", "firmware"), ("model, integrator carried over", "carry_over")):
        fit = lambda e, g: replay(e, g, min(np.arange(-.4, .41, .1), key=lambda b: ((replay(e, g, b, rule) - e["a"])[:e["k"]] ** 2).sum()), rule)
        Y = [[fit(e, g) for g in G] for e in R]; err = np.array([[((rel(y, e) - rel(e["a"], e))[e["k"]:] ** 2).mean() for y in Z] for Z, e in zip(Y, R)])
        best = [int(np.argmin(err[[j for j in np.where(firm)[0] if j != i]].mean(0))) for i in range(len(R))]
        P = [Y[i][best[i]] for i in range(len(R))]; c = np.array([two(y, e) for y, e in zip(P, R)]); q = np.array([err[i, best[i]] for i in range(len(R))])
        print(f"  {nm:30s} firm {c[firm].mean(0).round(2)}, gentle {c[~firm].mean(0).round(2)} | {line(P, firm)} | strength {np.mean(G[best]):.2f}, rms firm {q[firm].mean() ** .5:.2f} gentle {q[~firm].mean() ** .5:.2f}, correlation {np.corrcoef(c[:, 0], car[:, 0])[0, 1]:+.2f}")
    return R, car, firm


def contributions(R, firm, g=.75):
    """dip or no dip: level the car needs before the switch against the first level of EPB_01; then the braking error with one mechanism removed after the other"""
    B = [min(np.arange(-.4, .41, .05), key=lambda b: ((replay(e, g, b, "firmware") - e["a"])[:e["k"]] ** 2).sum()) for e in R]; X = []
    for e, b in zip(R, B):
        k = e["k"]; q = e["rq"][k - 1]
        if q > -.9: continue
        m = Loop(e["a"][0]); n = lambda x: None if np.isnan(x) else float(x)
        for j in range(k + 1): m.step(n(e["rq"][j]), n(e["er"][j]), e["coast"][j] + b, g)
        a = e["a"][k - 10:k].mean(); X.append((e["t"], q, a, (e["coast"][k - 10:k].mean() + b - a) / g, (m.ff + m.p) / K, -change(e["ax"], k)))
    X = np.array(X); d = X[:, 3] - X[:, 4]
    print(f"requests below -0.9: first EPB_01 level below the needed one in {(d > 0).sum()} stops, change of the car {X[d > 0, 5].mean():+.2f}; above it in {(d <= 0).sum()}, change {X[d <= 0, 5].mean():+.2f}; correlation {np.corrcoef(d, X[:, 5])[0, 1]:+.2f}")
    for x, y in zip(X, d): print("   %6.1f s  request %+.2f, car before %+.2f, needed level %.2f, first level %.2f, difference %+.2f, change of the car %+.2f" % (*x[:5], y, x[5]))
    tgt = lambda e: np.where(np.isnan(e["er"]), e["rq"], np.fmin(e["er"], np.nan_to_num(e["rq"])))
    print("braking error (actual - requested, + = too little): first 1 s of TSK_02, rest of TSK_02, 0-0.5 s and 0.5-1 s after the switch")
    for nm, I in (("firm", np.where(firm)[0]), ("gentle", np.where(~firm)[0])):
        for lab, Y in (("car", [e["a"] for e in R]), ("model", [replay(e, g, b, "firmware") for e, b in zip(R, B)]), ("model without reset", [replay(e, g, b, "carry_over") for e, b in zip(R, B)]),
                       ("  and brakes as strong as assumed", [replay(e, 1., b, "carry_over") for e, b in zip(R, B)])):
            w = lambda i, a, b: np.nanmean((Y[i] - tgt(R[i]))[a:b]) if b - a > 9 else np.nan
            print(f"  {nm:7s}{lab:34s}" + " ".join(f"{np.nanmean([w(i, a, b) for i in I for a, b in [(0, 50), (50, R[i]['k']), (R[i]['k'], R[i]['k'] + 25), (R[i]['k'] + 25, R[i]['k'] + 50)][c:c + 1]]):+.2f}" for c in range(4)))


if __name__ == "__main__":
    if len(sys.argv) > 1: R, _, firm = evaluate(logs(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../simos85/model"))); contributions(R, firm)
    else:
        for a in ((1., 0), (.6, 0), (.6, 1)): show(*a)
