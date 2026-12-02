#!/usr/bin/env python3
"""RFVD SENSOR-D Rev6 bench calibration tool (CAL-2).

Drives Procedure A (J702 curve), Procedure B (J701 curve and K) and the J701 session gain check
over the board's USB-CDC port, fits the data with a port of CAL-1's math (src/cal/cal_math.c),
writes the per-board record and keeps a CSV log of every point.

    python rfvd_cal.py --dry-run calibrate --carrier 1T5 --log cal.csv      # no hardware needed
    python rfvd_cal.py --port COM7 info
    python rfvd_cal.py --port COM7 --log cal.csv calibrate --carrier 1T5 --save
    python rfvd_cal.py --port COM7 session --carrier 1T5 --phase pre

Requirements: Python 3.8+, pyserial for a real board (pip install pyserial). Optional: pyvisa to
drive an SCPI signal generator (--visa), numpy for an extra cross-check of the fits.
The protocol and the method are documented in docs/CALIBRATION_02_WORKFLOW_AND_USB.md. Owner: CAL-2.
"""
import argparse
import csv
import datetime as _dt
import math
import random
import re
import sys
import time

PROTO = 1
FW_SETTLE_S = 1.1                       # firmware waits this long after starting acquisition
CARRIERS = [  # index = rfvd_carrier_t
    ("1T5", 63.866e6, "1.5 T 63.87 MHz"),
    ("MITS64", 64.000e6, "MITS 64.00 MHz"),
    ("3T", 127.732e6, "3 T 127.73 MHz"),
    ("MITS128", 128.000e6, "MITS 128.00 MHz"),
    ("2T89", 123.2e6, "2.89 T 123.2 MHz"),
]
J701_MAX_DBM = 20.0                     # never exceed (research report s5.2)
SESSION_DBM = (5.0, 10.0, 17.0)         # s5.6 / s5.10
FIT_PASS_DB = 0.2                       # s5.4: held-out points within +-0.2 dB from 0.3 V up,
FIT_PASS_LOW_DB = 1.0                   #       within +-1 dB below 0.3 V
FIT_PASS_V = 0.3
K_RANGE = (1.0, 1.2)
K_SPREAD_MAX_DB = 0.05
K_VMIN, K_VMAX = 0.3, 2.8              # s5.5 step 4: substitution targets, V J702-equivalent
G_PASS_DB = 0.1
DRIFT_FLAG_DB = 0.3
UFL_RATED = 30                          # Hirose U.FL-R-SMT-1: 30 insertions/extractions

# --------------------------------------------------------------------------- math (CAL-1 port)
# Line-for-line port of src/cal/cal_math.c (CAL-1, 2026-10-16): ls_fit, cal_fit_linear,
# cal_k_from_substitution, cal_fit_temperature, cal_session_gain. Keep the two in step.
CAL_ERR_RATIO_FLOOR = 1.0e-3
CAL_MATH_ALPHA_MAX_PER_C = 0.005
CAL_MATH_BETA_MAX_V_PER_C = 0.002
CAL_MATH_G_MIN = 0.70795
CAL_MATH_G_MAX = 1.41254
T_REF_C = 25.0


class FitError(Exception):
    pass


def _ls_fit(x, y, held=None, x0=0.0):
    pts = [(xi - x0, yi) for i, (xi, yi) in enumerate(zip(x, y)) if not (held and held[i])]
    m = len(pts)
    if m < 2:
        raise FitError("fewer than two fit points")
    mx = sum(p[0] for p in pts) / m
    my = sum(p[1] for p in pts) / m
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
    sx2 = sum(p[0] ** 2 for p in pts)
    if not sxx > 1e-12 * sx2 + 1e-30:
        raise FitError("no spread in x")
    s = sxy / sxx
    return s, my - s * mx, m


def cal_fit_linear(x, y, held=None):
    """y = slope x + intercept on the points not held out; ADI Eq. 13 error on the held-out ones."""
    if len(x) < 2 or len(x) != len(y) or not all(map(math.isfinite, list(x) + list(y))):
        raise FitError("bad input")
    s, b, n_fit = _ls_fit(x, y, held)
    if not s > 0.0:
        raise FitError("slope not positive (wiring or sign error)")
    n_held = sum(1 for h in (held or []) if h)
    use_held = n_held > 0
    errs = []
    for i, (xi, yi) in enumerate(zip(x, y)):
        is_held = bool(held and held[i])
        if is_held != use_held or not xi > 0.0:
            continue
        ratio = max((yi - b) / (s * xi), CAL_ERR_RATIO_FLOOR)
        errs.append(20.0 * math.log10(ratio))
    res = math.sqrt(sum(e * e for e in errs) / len(errs)) if errs else 0.0
    return {"slope": s, "intercept": b, "residual_db": res,
            "max_err_db": max((abs(e) for e in errs), default=0.0), "n_fit": n_fit, "n_heldout": n_held}


def cal_k_from_substitution(vinc, out701, vj702, out702):
    """K = V_inc / V_J702 at equal output, J701 curve interpolated between the closest outputs."""
    if len(vinc) < 2 or len(vj702) < 1:
        raise FitError("need >= 2 J701 and >= 1 J702 points")
    ks = []
    for vj, y in zip(vj702, out702):
        if not vj > 0.0:
            continue
        lo = hi = None
        for i, o in enumerate(out701):
            if o <= y and (lo is None or o > out701[lo]):
                lo = i
            if o >= y and (hi is None or o < out701[hi]):
                hi = i
        if lo is None or hi is None:
            continue                    # no extrapolation
        dy = out701[hi] - out701[lo]
        vi = vinc[lo] + (y - out701[lo]) * (vinc[hi] - vinc[lo]) / dy if dy > 0 else 0.5 * (vinc[lo] + vinc[hi])
        if vi > 0:
            ks.append(vi / vj)
    if not ks:
        raise FitError("no J702 point inside the J701 output range")
    return sum(ks) / len(ks), 20.0 * math.log10(max(ks) / min(ks)), len(ks)


def cal_fit_temperature(t_c, slope, intercept):
    c, s25, _ = _ls_fit(t_c, slope, None, T_REF_C)
    if not s25 > 0:
        raise FitError("slope at 25 degC not positive")
    alpha = c / s25
    beta, _, _ = _ls_fit(t_c, intercept, None, T_REF_C)
    if abs(alpha) > CAL_MATH_ALPHA_MAX_PER_C or abs(beta) > CAL_MATH_BETA_MAX_V_PER_C:
        raise FitError("temperature coefficient outside the sanity bound")
    return alpha, beta


def cal_session_gain(j701_slope_bench, j701_int_bench, vinc, out):
    """g = slope_now / slope_bench; 0.0 on failure or outside +-3 dB (as CAL-1)."""
    if not (j701_slope_bench > 0) or not vinc or any(v <= 0 for v in vinc):
        return 0.0
    try:
        if len(vinc) < 2:
            raise FitError("one level")
        s_now, _, _ = _ls_fit(vinc, out)
    except FitError:
        s_now = sum((o - j701_int_bench) / v for v, o in zip(vinc, out)) / len(vinc)
    g = s_now / j701_slope_bench
    return g if CAL_MATH_G_MIN <= g <= CAL_MATH_G_MAX else 0.0


def fit_pass(x, y, held, ovl, fit):
    """Same rule as the firmware (cal_proc.c fit_pass): Eq. 13 errors of the held-out points."""
    hi = lo = 0.0
    n = 0
    for xi, yi, h, o in zip(x, y, held, ovl):
        if not h or o or not xi > 0:
            continue
        e = abs(db(max((yi - fit["intercept"]) / (fit["slope"] * xi), CAL_ERR_RATIO_FLOOR)))
        if xi >= FIT_PASS_V:
            hi = max(hi, e)
        else:
            lo = max(lo, e)
        n += 1
    return n > 0 and hi <= FIT_PASS_DB and lo <= FIT_PASS_LOW_DB, hi, lo


def dbm_to_vpk(dbm):
    return math.sqrt(2.0 * (10 ** (dbm / 10.0) / 1000.0) * 50.0)


def vpk_to_dbm(v):
    return 10.0 * math.log10(v * v / 100.0 * 1000.0)


def db(r):
    return 20.0 * math.log10(r) if r > 0 else -999.0


def log_levels(vmin, vmax, n):
    return [vmin * (vmax / vmin) ** (i / (n - 1)) for i in range(n)]


def rtc_now():
    """Seconds since 2000-01-01 00:00:00 UTC (platform_rtc_seconds)."""
    return int((_dt.datetime.now(_dt.timezone.utc) - _dt.datetime(2000, 1, 1, tzinfo=_dt.timezone.utc)).total_seconds())


# --------------------------------------------------------------------------- protocol
_KV = re.compile(r'(\w+)=("[^"]*"|\S+)')


def parse_kv(line):
    out = {}
    for k, v in _KV.findall(line):
        v = v.strip('"')
        try:
            out[k] = int(v, 0) if re.fullmatch(r"[+-]?(0x[0-9A-Fa-f]+|\d+)", v) else float(v)
        except ValueError:
            out[k] = v
    return out


class Reply:
    def __init__(self, final, data, prompts):
        self.final = final
        self.data = data
        self.prompts = prompts
        self.ok = final.startswith("OK")
        self.kv = parse_kv(final)
        self.code = 0
        if not self.ok:
            m = re.match(r"ERR (-?\d+)", final)
            self.code = int(m.group(1)) if m else -1

    def __repr__(self):
        return self.final


class BoardError(Exception):
    pass


class SerialBoard:
    """Talks to the firmware over the CDC port (pyserial). Lines: '* ' data, '! ' prompts,
    '# ' firmware log, then exactly one 'OK ...' or 'ERR <code> ...' per command."""

    def __init__(self, port, timeout=5.0, logfile=None):
        try:
            import serial      # imported here so --dry-run needs nothing installed
        except ImportError:
            raise SystemExit("pyserial is not installed: pip install pyserial (or use --dry-run)")
        self.ser = serial.Serial(port, 115200, timeout=0.2)   # CDC ignores the baud rate
        self.ser.dtr = True                                   # firmware treats DTR as "host present"
        self.timeout = timeout
        self.logfile = logfile
        time.sleep(0.2)
        self.ser.reset_input_buffer()

    def _readline(self, deadline):
        buf = b""
        while time.time() < deadline:
            c = self.ser.read(1)
            if not c:
                continue
            if c == b"\n":
                return buf.decode("ascii", "replace").rstrip("\r")
            buf += c
        raise BoardError("timeout waiting for the board")

    def cmd(self, line, timeout=None, echo_prompts=True):
        self.ser.write((line + "\n").encode("ascii"))
        deadline = time.time() + (timeout or self.timeout)
        data, prompts = [], []
        while True:
            s = self._readline(deadline)
            if s.startswith("# "):
                if self.logfile:
                    self.logfile.write(s[2:] + "\n")
            elif s.startswith("* "):
                data.append(s[2:])
            elif s.startswith("! "):
                prompts.append(s[2:])
                if echo_prompts:
                    print("  board:", s[2:])
            elif s.startswith("OK") or s.startswith("ERR"):
                return Reply(s, data, prompts)

    def close(self):
        self.ser.close()


class SimBoard:
    """Simulated board for --dry-run: the same replies as the firmware (docs/CALIBRATION_02_WORKFLOW_AND_USB.md s5), with a
    linear detector model, small curvature, noise, the AD7380 overload flag, and Python copies of
    the firmware's point tables, fits, record and session check."""

    MODEL = {0: (0.08115, 1.083, 18.48), 1: (0.08105, 1.0827, 18.50), 2: (0.07092, 1.051, 21.15),
             3: (0.07070, 1.0507, 21.20), 4: (0.07355, 1.0594, 20.40)}   # slope_25, K, fs_ext (CAL-1 model)

    def __init__(self, seed=1):
        self.rng = random.Random(seed)
        self.true = {}
        for c, (s, k, fs) in self.MODEL.items():
            s_true = s * (1 + self.rng.gauss(0, 0.08))           # board-to-board +-10-15 % (guide s04)
            self.true[c] = {"s": s_true, "k": k * (1 + self.rng.gauss(0, 0.01)), "b": -0.005, "curv": 0.0004}
        self.stim = ("NONE", 0.0)
        self.carrier = 0
        self.tmp = 35.0
        self.a = {c: [] for c in range(5)}
        self.b = {c: [] for c in range(5)}
        self.a_c = self.b_c = None
        self.a_pass = {c: False for c in range(5)}
        self.b_pass = {c: False for c in range(5)}
        self.work = self._defaults()
        self.active = self._defaults()
        self.seq = 0
        self.session = None
        self.g = 1.0
        self.g_valid = False
        self.uid = "SIM0DRYRUN00000000000001"

    def _defaults(self):
        rec = {"caltime": 0, "r701": 50.0, "rprobe": 3000.0, "rinj": 3320.0, "mate701": 0, "mate702": 0, "c": {}}
        for c, (s, k, fs) in self.MODEL.items():
            rec["c"][c] = {"valid": 0, "model": 1, "npts": 0, "slope25": s, "int25": -0.005, "alpha": 0.0, "beta": 0.0,
                           "k": k, "kspread": 0.0, "j701slope": s / k, "j701int": -0.005, "fsext": fs,
                           "fsmcu": fs * 1.267, "resdb": 0.0, "tcal": 25.0}
        return rec

    def preset_calibrated(self, drift_db):
        """Dry-run session check: pretend Procedures A/B ran (record = truth), then let the
        detector gain drift by drift_db, which the session check should report as g."""
        for c, t in self.true.items():
            cc = self.active["c"][c]
            cc.update(valid=1, model=0, slope25=t["s"], int25=t["b"], k=t["k"], j701slope=t["s"] / t["k"], j701int=t["b"], tcal=25.0)
        self.seq = 1
        for t in self.true.values():
            t["s"] *= 10 ** (drift_db / 20.0)

    # ---- the physics ----
    def set_stimulus(self, port, volts):
        self.stim = (port, volts)

    def _out(self, n_avg=50):
        t = self.true[self.carrier]
        port, v = self.stim
        if port == "J702":
            vin = v
        elif port == "J701":
            vin = v / t["k"]                                     # J702-equivalent (s5.2)
        else:
            vin = 0.0
        out = t["s"] * vin * (1 - t["curv"] * vin) + t["b"] + self.rng.gauss(0, 0.0003) / math.sqrt(n_avg)
        ovl = out > 1.50                                         # VENV_BUF 2.55 V hand-over (~18.5 V at J702)
        self.tmp += self.rng.gauss(0, 0.01)
        return out, abs(self.rng.gauss(4e-5, 1e-5)), ovl

    # ---- protocol ----
    def cmd(self, line, timeout=None, echo_prompts=True):
        tok = line.split()
        v = tok[0].upper() if tok else ""
        sub = tok[1].upper() if len(tok) > 1 else ""
        try:
            return self._dispatch(v, sub, tok)
        except (ValueError, IndexError) as e:
            return Reply("ERR -4 %s" % e, [], [])

    def _carrier(self, t):
        names = {n.upper(): i for i, (n, _, _) in enumerate(CARRIERS)}
        return int(t) if t.isdigit() else names[t.upper()]

    def _point(self, table, x, opt, window):
        out, std, ovl = self._out()
        i = len(table)
        held = 1 if opt == "HELD" else 0 if opt == "FIT" else i & 1
        p = {"x": x, "out": out, "std": std, "n": max(1, window // 10), "held": held, "t": self.tmp, "ovl": int(ovl)}
        table.append(p)
        return i, p

    def _dispatch(self, v, sub, tok):
        R = lambda s, d=None: Reply(s, d or [], [])
        if v == "ID?":
            return R("OK ID board=RFVD-SENSOR-D-Rev6 fw=rfvd-rev6-0.1.0-sim proto=%d uid=%s dev=0x10036450" % (PROTO, self.uid))
        if v == "STATUS?":
            valid = sum(1 << c for c in range(5) if self.active["c"][c]["valid"])
            return R("OK STATUS app=IDLE carrier=%d pm=RECORD sd=MOUNTED rec=%s seq=%d valid=0x%02X edited=0 g=%.6f g_valid=%d "
                     "mate701=%d mate702=%d meas=0 session=0 acq=0 crs=SYNC trim=32 drops=0"
                     % (self.carrier, "SD" if self.seq else "DEFAULT", self.seq, valid, self.g, int(self.g_valid),
                        self.active["mate701"], self.active["mate702"]))
        if v == "TEMP?":
            return R("OK TEMP tmp117=%.4f tmp_ok=1 sht40=%.3f rh=31.00 sht_ok=1 die=41.20 rtc=%d" % (self.tmp, self.tmp - 0.6, rtc_now()))
        if v in ("LOG", "RTC"):
            return R("OK %s %s" % (v, tok[1] if len(tok) > 1 else ""))
        if v == "RTC?":
            return R("OK RTC rtc=%d" % rtc_now())
        if v == "CARRIER":
            self.carrier = self._carrier(tok[1])
            return R('OK CARRIER carrier=%d short=%s name="%s"' % (self.carrier, CARRIERS[self.carrier][0], CARRIERS[self.carrier][2]))
        if v == "MEASURE":
            out, std, ovl = self._out()
            return R("OK MEAS mean=%.7f std=%.7f n=50 ms=500 eref=1.10000 tmp117=%.3f vsys=7.600 ovl=%d" % (out, std, self.tmp, ovl))
        if v == "PROCA" and sub == "BEGIN":
            self.a_c = self.carrier = self._carrier(tok[2])
            self.a[self.a_c] = []
            return R("OK A BEGIN c=%d" % self.a_c)
        if v == "PROCA" and sub == "POINT":
            x = float(tok[2])
            opt = tok[-1].upper() if tok[-1].upper() in ("FIT", "HELD") else ""
            win = int(tok[3]) if len(tok) > 3 and tok[3].isdigit() else 500
            i, p = self._point(self.a[self.a_c], x, opt, win)
            return R("OK A c=%d i=%d v=%.7g out=%.7f std=%.7f n=%d held=%d t=%.3f eref=1.10000 ovl=%d"
                     % (self.a_c, i, x, p["out"], p["std"], p["n"], p["held"], p["t"], p["ovl"]))
        if v == "PROCB" and sub == "BEGIN":
            self.b_c = self.carrier = self._carrier(tok[2])
            self.b[self.b_c] = []
            return R("OK B BEGIN c=%d" % self.b_c)
        if v == "PROCB" and sub in ("POINT", "POINTV"):
            x = float(tok[2])
            vinc = dbm_to_vpk(x) if sub == "POINT" else x
            if vpk_to_dbm(vinc) > J701_MAX_DBM + 0.05:
                return R("ERR -10 J701 level must be -30..+20 dBm")
            opt = tok[-1].upper() if tok[-1].upper() in ("FIT", "HELD") else ""
            i, p = self._point(self.b[self.b_c], vinc, opt, 500)
            return R("OK B c=%d i=%d dbm=%.3f vinc=%.7g out=%.7f std=%.7f n=%d held=%d t=%.3f eref=1.10000 ovl=%d"
                     % (self.b_c, i, vpk_to_dbm(vinc), vinc, p["out"], p["std"], p["n"], p["held"], p["t"], p["ovl"]))
        if v == "PROCA" and sub == "FIT":
            c = self._carrier(tok[2]) if len(tok) > 2 else self.a_c
            pts = [p for p in self.a[c] if not p["ovl"]]
            try:
                f = cal_fit_linear([p["x"] for p in pts], [p["out"] for p in pts], [p["held"] for p in pts])
            except FitError as e:
                return R("ERR -10 fit failed (%s)" % e)
            cc = self.work["c"][c]
            tcal = sum(p["t"] for p in self.a[c]) / len(self.a[c])
            m = 1 + cc["alpha"] * (tcal - 25)
            cc.update(slope25=f["slope"] / m, int25=f["intercept"] - cc["beta"] * (tcal - 25), npts=f["n_fit"],
                      resdb=f["residual_db"], tcal=tcal, model=0)
            ovl = [p["x"] for p in self.a[c] if p["ovl"]]
            if ovl:
                cc["fsext"] = min(ovl)
            ok, hi, lo = fit_pass([p["x"] for p in self.a[c]], [p["out"] for p in self.a[c]],
                                  [p["held"] for p in self.a[c]], [p["ovl"] for p in self.a[c]], f)
            self.a_pass[c] = ok
            cc["valid"] = int(self.a_pass[c] and self.b_pass[c])
            return R("OK AFIT c=%d slope=%.7g int=%.7g slope25=%.7g int25=%.7g res_db=%.4f max_db=%.4f hi_db=%.4f lo_db=%.4f nfit=%d nheld=%d tcal=%.2f fsext=%.4g pass=%d"
                     % (c, f["slope"], f["intercept"], cc["slope25"], cc["int25"], f["residual_db"], f["max_err_db"],
                        hi, lo, f["n_fit"], f["n_heldout"], tcal, cc["fsext"], int(self.a_pass[c])))
        if v == "PROCB" and sub == "FIT":
            c = self._carrier(tok[2]) if len(tok) > 2 else self.b_c
            pts = [p for p in self.b[c] if not p["ovl"]]
            try:
                f = cal_fit_linear([p["x"] for p in pts], [p["out"] for p in pts], [p["held"] for p in pts])
            except FitError as e:
                return R("ERR -10 J701 fit failed (%s)" % e)
            cc = self.work["c"][c]
            cc.update(j701slope=f["slope"], j701int=f["intercept"])
            a = [p for p in self.a[c] if not p["ovl"] and K_VMIN <= p["x"] <= K_VMAX]
            try:
                k, spread, _ = cal_k_from_substitution([p["x"] for p in pts], [p["out"] for p in pts],
                                                       [p["x"] for p in a], [p["out"] for p in a])
                krc = 0
                cc.update(k=k, kspread=spread)
            except FitError:
                k, spread, krc = float("nan"), float("nan"), -10
            self.b_pass[c] = krc == 0 and K_RANGE[0] <= k <= K_RANGE[1] and abs(spread) <= K_SPREAD_MAX_DB
            cc["valid"] = int(self.a_pass[c] and self.b_pass[c])
            tb = sum(p["t"] for p in self.b[c]) / len(self.b[c])
            return R("OK BFIT c=%d j701slope=%.7g j701int=%.7g res_db=%.4f max_db=%.4f nfit=%d nheld=%d tb=%.2f k=%.6g kspread_db=%.4f krc=%d pass=%d"
                     % (c, f["slope"], f["intercept"], f["residual_db"], f["max_err_db"], f["n_fit"], f["n_heldout"], tb,
                        k, spread, krc, int(self.b_pass[c])))
        if v == "REC" and sub == "SHOW":
            rec = self.active if len(tok) > 2 and tok[2].upper() == "ACTIVE" else self.work
            d = ["REC uid=%s magic=0x4C414352 ver=1 crc=0x00000000 caltime=%d r701=%g rprobe=%g rinj=%g mate701=%d mate702=%d"
                 % (self.uid, rec["caltime"], rec["r701"], rec["rprobe"], rec["rinj"], rec["mate701"], rec["mate702"])]
            for c in range(5):
                cc = rec["c"][c]
                d.append("C c=%d name=%s " % (c, CARRIERS[c][0]) + " ".join("%s=%.7g" % (k, cc[k]) for k in
                         ("valid", "model", "npts", "slope25", "int25", "alpha", "beta", "k", "kspread", "j701slope",
                          "j701int", "fsext", "fsmcu", "resdb", "tcal")))
            return R("OK REC WORKING edited=0", d)
        if v == "REC" and sub == "SET":
            if len(tok) == 5:
                self.work["c"][self._carrier(tok[2])][tok[3].lower()] = float(tok[4])
            else:
                self.work[tok[2].lower()] = float(tok[3])
            return R("OK REC SET %s=%s" % (tok[-2], tok[-1]))
        if v == "REC" and sub == "SAVE":
            self.seq += 1
            self.work["mate701"], self.work["mate702"] = self.active["mate701"], self.active["mate702"]
            self.active = {k: (dict((c, dict(cc)) for c, cc in vv.items()) if k == "c" else vv) for k, vv in self.work.items()}
            return R("OK SAVE seq=%d sd=0 flash=0 partial=0 crc=0x12345678" % self.seq)
        if v == "SESSION" and sub == "BEGIN":
            c = self._carrier(tok[2])
            self.carrier = c
            self.session = {"c": c, "phase": tok[3].upper() if len(tok) > 3 else "PRE", "vinc": [], "out": []}
            return R("OK S BEGIN c=%d phase=%s" % (c, self.session["phase"]))
        if v == "SESSION" and sub == "POINT":
            dbm = float(tok[2])
            out, std, ovl = self._out()
            self.session["vinc"].append(dbm_to_vpk(dbm))
            self.session["out"].append(out)
            return R("OK S i=%d dbm=%+.2f vinc=%.6f out=%.7f std=%.7f n=100 ovl=%d"
                     % (len(self.session["out"]) - 1, dbm, dbm_to_vpk(dbm), out, std, ovl))
        if v == "SESSION" and sub == "END":
            s = self.session
            cc = self.active["c"][s["c"]]
            g = cal_session_gain(cc["j701slope"], cc["j701int"], s["vinc"], s["out"])
            self.session = None
            if g <= 0:
                return R("ERR -10 session check failed")
            self.g, self.g_valid = g, True
            return R("OK SESSION c=%d g=%.6f g_db=%.4f pass=%d phase=%s n=%d drift_db=0.0000 flag=0 model=%d"
                     % (s["c"], g, db(g), int(abs(db(g)) <= G_PASS_DB), s["phase"], len(s["out"]), cc["model"]))
        if v == "MATE?":
            return R("OK MATE j701=%d j702=%d rated=30" % (self.active["mate701"], self.active["mate702"]))
        if v == "MATE":
            key = "mate701" if tok[1].upper() == "J701" else "mate702"
            self.active[key] += 1
            n = self.active[key]
            return R("OK MATE %s count=%d rated=30 state=%s saved=0" % (tok[1].upper(), n, "OVER_RATING" if n >= 30 else "NEAR_RATING" if n >= 25 else "OK"))
        if v == "SELFTEST":
            return R("OK SELFTEST n=1 fail=0 warn=0", ["ST TEMPS PASS TMP117 35.00C SHT40 34.4C 31%RH"])
        return R("ERR -4 unknown command")

    def close(self):
        pass


# --------------------------------------------------------------------------- generator, meter, operator
class Operator:
    def __init__(self, auto):
        self.auto = auto

    def ask(self, text, default=None):
        if self.auto:
            print("  [dry-run] %s -> %s" % (text, default))
            return default
        s = input("  %s%s: " % (text, " [%s]" % default if default is not None else ""))
        return s.strip() or default

    def confirm(self, text):
        if self.auto:
            print("  [dry-run] %s" % text)
            return
        input("  %s  (Enter when done) " % text)


class ManualGen:
    """The operator sets the generator; the tool says what to set."""

    def __init__(self, op):
        self.op = op

    def set(self, freq_hz, dbm, note=""):
        self.op.confirm("Set the generator to %.4f MHz, %+.2f dBm, RF on. %s" % (freq_hz / 1e6, dbm, note))

    def off(self):
        self.op.confirm("RF off.")


class ScpiGen:
    """SCPI signal generator over pyvisa (common FREQ/POW/OUTP commands)."""

    def __init__(self, resource):
        try:
            import pyvisa
        except ImportError:
            raise SystemExit("pyvisa is not installed: pip install pyvisa (or drop --visa)")
        self.inst = pyvisa.ResourceManager().open_resource(resource)
        print("  generator:", self.inst.query("*IDN?").strip())

    def set(self, freq_hz, dbm, note=""):
        self.inst.write("FREQ %.1f HZ" % freq_hz)
        self.inst.write("POW %.2f DBM" % dbm)
        self.inst.write("OUTP ON")
        time.sleep(0.3)

    def off(self):
        self.inst.write("OUTP OFF")


class SimGen:
    def __init__(self, sim):
        self.sim = sim
        self.port = "NONE"
        self.volts = 0.0

    def route(self, port, volts):
        self.port, self.volts = port, volts
        self.sim.set_stimulus(port, volts)

    def set(self, freq_hz, dbm, note=""):
        pass

    def off(self):
        self.sim.set_stimulus("NONE", 0.0)


# --------------------------------------------------------------------------- CSV log
RUN_ID = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
CSV_FIELDS = ["time", "run", "uid", "proc", "carrier", "freq_hz", "gen_dbm", "x_v", "out_v", "std_v", "n", "held", "ovl",
              "tmp117_c", "eref_v", "note"]


class CsvLog:
    def __init__(self, path):
        self.f = open(path, "a", newline="") if path else None
        self.w = csv.DictWriter(self.f, fieldnames=CSV_FIELDS) if self.f else None
        if self.f and self.f.tell() == 0:
            self.w.writeheader()

    def row(self, **kw):
        if self.w:
            kw.setdefault("time", _dt.datetime.now().isoformat(timespec="seconds"))
            kw.setdefault("run", RUN_ID)
            self.w.writerow({k: kw.get(k, "") for k in CSV_FIELDS})
            self.f.flush()

    def close(self):
        if self.f:
            self.f.close()


# --------------------------------------------------------------------------- procedures
def must(r, what):
    if not r.ok:
        raise BoardError("%s: %s" % (what, r.final))
    return r


def carrier_index(s):
    names = {n.upper(): i for i, (n, _, _) in enumerate(CARRIERS)}
    if s.isdigit() and int(s) < len(CARRIERS):
        return int(s)
    if s.upper() in names:
        return names[s.upper()]
    raise argparse.ArgumentTypeError("carrier: 0-4 or one of %s" % ", ".join(names))


def meas_timeout(window_ms):
    return window_ms / 1000.0 + FW_SETTLE_S + 4.0


def read_rec(board, active=False):
    r = must(board.cmd("REC SHOW" + (" ACTIVE" if active else "")), "REC SHOW")
    rec = {"c": {}}
    for d in r.data:
        kv = parse_kv(d)
        if d.startswith("REC"):
            rec.update(kv)
        elif d.startswith("C "):
            rec["c"][int(kv["c"])] = kv
    return rec


def proc_a(ctx, c, levels, window, up_down):
    board, gen, op, log = ctx["board"], ctx["gen"], ctx["op"], ctx["log"]
    f_hz = CARRIERS[c][1]
    print("\n== Procedure A, %s: J701 bare, J702 driven from the reference tee, RECORD mode, warm board" % CARRIERS[c][2])
    must(board.cmd("PROCA BEGIN %d" % c), "PROCA BEGIN")
    seq = list(levels) + (list(reversed(levels)) if up_down else [])
    pts = []
    for v_target in seq:
        p_node_dbm = vpk_to_dbm(v_target)
        gen_dbm = p_node_dbm - ctx["chain_gain_db"]
        if ctx["sim"]:
            ctx["gen"].route("J702", v_target)
        gen.set(f_hz, gen_dbm, "Target %.4g V peak at J702 (node %+.2f dBm)." % (v_target, p_node_dbm))
        default = "%.3f" % (p_node_dbm - ctx["a30_db"])
        s = op.ask("Power-sensor reading after the %.1f dB pad, dBm (or 'V=<volts>')" % ctx["a30_db"], default)
        if s.upper().startswith("V="):
            v = float(s[2:])
        else:
            v = dbm_to_vpk(float(s) + ctx["a30_db"]) * ctx["adapter_factor"]
        r = must(board.cmd("PROCA POINT %.6g %d" % (v, window), timeout=meas_timeout(window)), "PROCA POINT")
        kv = r.kv
        pts.append(kv)
        log.row(uid=ctx["uid"], proc="A", carrier=c, freq_hz=f_hz, gen_dbm="%.2f" % gen_dbm, x_v=kv["v"], out_v=kv["out"],
                std_v=kv["std"], n=kv["n"], held=kv["held"], ovl=kv["ovl"], tmp117_c=kv["t"], eref_v=kv.get("eref", ""))
        print("  A %2d  V_J702 %8.4f V  out %.6f V  std %.2e  held %d%s" % (kv["i"], kv["v"], kv["out"], kv["std"], kv["held"],
                                                                           "  OVERLOAD" if kv["ovl"] else ""))
    gen.off()
    return pts


def proc_b(ctx, c, dbm_levels, window, up_down):
    board, gen, op, log = ctx["board"], ctx["gen"], ctx["op"], ctx["log"]
    f_hz = CARRIERS[c][1]
    print("\n== Procedure B, %s: J702 on the U.FL 50 ohm termination (never open), J701 driven" % CARRIERS[c][2])
    op.confirm("Terminate J702 with the U.FL 50 ohm load, connect the 10 dB pad output to J701.")
    must(board.cmd("PROCB BEGIN %d" % c), "PROCB BEGIN")
    seq = list(dbm_levels) + (list(reversed(dbm_levels)) if up_down else [])
    pts = []
    for dbm in seq:
        if dbm > J701_MAX_DBM:
            raise SystemExit("refusing %+.1f dBm: J701 maximum is +20 dBm" % dbm)
        if ctx["sim"]:
            ctx["gen"].route("J701", dbm_to_vpk(dbm))
        gen.set(f_hz, dbm + ctx["pad_db"], "Plane P (pad output) should read %+.2f dBm." % dbm)
        s = op.ask("Sensor reading at plane P, dBm", "%.3f" % dbm)
        p_dbm = float(s)
        if p_dbm > J701_MAX_DBM + 0.05:
            raise SystemExit("plane P reads %+.2f dBm, above the +20 dBm J701 limit: stop" % p_dbm)
        vinc = dbm_to_vpk(p_dbm)
        r = must(board.cmd("PROCB POINTV %.6g %d" % (vinc, window), timeout=meas_timeout(window)), "PROCB POINTV")
        kv = r.kv
        pts.append(kv)
        log.row(uid=ctx["uid"], proc="B", carrier=c, freq_hz=f_hz, gen_dbm="%.2f" % p_dbm, x_v=kv["vinc"], out_v=kv["out"],
                std_v=kv["std"], n=kv["n"], held=kv["held"], ovl=kv["ovl"], tmp117_c=kv["t"], eref_v=kv.get("eref", ""))
        print("  B %2d  %+6.2f dBm  V_inc %.4f V  out %.6f V  held %d" % (kv["i"], p_dbm, vinc, kv["out"], kv["held"]))
    gen.off()
    return pts


def host_fits(a_pts, b_pts, rec_c):
    """CAL-1 math on the collected points; slope_25/intercept_25 with the record's linear model."""
    res = {}
    if a_pts:
        a = [p for p in a_pts if not p["ovl"]]
        f = cal_fit_linear([p["v"] for p in a], [p["out"] for p in a], [p["held"] for p in a])
        tcal = sum(p["t"] for p in a_pts) / len(a_pts)
        m = 1 + float(rec_c.get("alpha", 0.0)) * (tcal - 25)
        ok, hi, lo = fit_pass([p["v"] for p in a_pts], [p["out"] for p in a_pts], [p["held"] for p in a_pts],
                              [p["ovl"] for p in a_pts], f)
        f.update(tcal=tcal, slope25=f["slope"] / m, int25=f["intercept"] - float(rec_c.get("beta", 0.0)) * (tcal - 25),
                 pass_=ok, hi_db=hi, lo_db=lo)
        ovl = [p["v"] for p in a_pts if p["ovl"]]
        f["fsext"] = min(ovl) if ovl else None
        res["A"] = f
    if b_pts:
        b = [p for p in b_pts if not p["ovl"]]
        f = cal_fit_linear([p["vinc"] for p in b], [p["out"] for p in b], [p["held"] for p in b])
        res["B"] = f
        if a_pts:
            a = [p for p in a_pts if not p["ovl"] and K_VMIN <= p["v"] <= K_VMAX]
            k, spread, used = cal_k_from_substitution([p["vinc"] for p in b], [p["out"] for p in b],
                                                      [p["v"] for p in a], [p["out"] for p in a])
            f.update(k=k, kspread=spread, k_used=used,
                     pass_=K_RANGE[0] <= k <= K_RANGE[1] and abs(spread) <= K_SPREAD_MAX_DB)
    _numpy_crosscheck(a_pts, b_pts, res)
    return res


def _numpy_crosscheck(a_pts, b_pts, res):
    try:
        import numpy as np
    except ImportError:
        return
    for key, pts, xk in (("A", a_pts, "v"), ("B", b_pts, "vinc")):
        if key in res and pts:
            p = [q for q in pts if not q["ovl"] and not q["held"]]
            s, b = np.polyfit([q[xk] for q in p], [q["out"] for q in p], 1)
            if abs(s / res[key]["slope"] - 1) > 1e-6:
                print("  WARNING: numpy cross-check of fit %s differs (%.9g vs %.9g)" % (key, s, res[key]["slope"]))


def compare(name, host, board_kv, keys):
    worst = 0.0
    for hk, bk in keys:
        if bk in board_kv and host.get(hk) not in (None,):
            h, bv = float(host[hk]), float(board_kv[bk])
            rel = abs(h - bv) / max(abs(h), 1e-12)
            worst = max(worst, rel)
    flag = "OK" if worst < 1e-4 else "MISMATCH"
    print("  firmware vs host %s fit: worst relative difference %.2e  %s" % (name, worst, flag))
    return flag == "OK"


def write_record(ctx, c, fits, save):
    board = ctx["board"]
    sets = []
    if "A" in fits:
        A = fits["A"]
        sets += [("slope25", A["slope25"]), ("int25", A["int25"]), ("npts", A["n_fit"]), ("resdb", A["residual_db"]),
                 ("tcal", A["tcal"]), ("model", 0)]
        if A["fsext"]:
            sets.append(("fsext", A["fsext"]))
    if "B" in fits:
        B = fits["B"]
        sets += [("j701slope", B["slope"]), ("j701int", B["intercept"])]
        if "k" in B:
            sets += [("k", B["k"]), ("kspread", B["kspread"])]
    ok = "A" in fits and "B" in fits and fits["A"]["pass_"] and fits["B"].get("pass_", False)
    sets.append(("valid", 1 if ok else 0))
    for field, val in sets:
        txt = ("%d" % val) if isinstance(val, int) else ("%.7g" % val)
        must(board.cmd("REC SET %d %s %s" % (c, field, txt)), "REC SET %s" % field)
    must(board.cmd("REC SET caltime %d" % rtc_now()), "REC SET caltime")
    print("  record fields written for carrier %d (valid=%d)" % (c, 1 if ok else 0))
    if save:
        r = must(board.cmd("REC SAVE", timeout=8.0), "REC SAVE")
        print("  saved: seq %s, SD rc %s, flash rc %s" % (r.kv.get("seq"), r.kv.get("sd"), r.kv.get("flash")))
    else:
        print("  not saved (add --save, or send REC SAVE)")
    return ok


def print_fits(fits):
    if "A" in fits:
        A = fits["A"]
        print("  A: slope %.6g V/V  intercept %+.5f V  slope25 %.6g  T %.2f C" % (A["slope"], A["intercept"], A["slope25"], A["tcal"]))
        print("     held-out rms %.3f dB; worst %.3f dB at >= 0.3 V, %.3f dB below  %s"
              % (A["residual_db"], A["hi_db"], A["lo_db"], "PASS" if A["pass_"] else "FAIL (s5.4: +-0.2 dB / +-1 dB)"))
    if "B" in fits:
        B = fits["B"]
        print("  B: J701 slope %.6g V/V  intercept %+.5f V  held-out max %.3f dB" % (B["slope"], B["intercept"], B["max_err_db"]))
        if "k" in B:
            print("     K %.5f (%+.3f dB) from %d levels, spread %.4f dB  %s" % (B["k"], db(B["k"]), B["k_used"], B["kspread"],
                  "PASS" if B["pass_"] else "FAIL (K outside 1.0-1.2 or spread > 0.05 dB)"))


def run_session(ctx, c, phase):
    board, gen, op, log = ctx["board"], ctx["gen"], ctx["op"], ctx["log"]
    f_hz = CARRIERS[c][1]
    print("\n== J701 session gain check (%s), %s" % (phase, CARRIERS[c][2]))
    op.confirm("Zone III: J702 on the U.FL 50 ohm termination, generator via the 10 dB pad to J701.")
    rec = read_rec(board, active=True)["c"][c]
    must(board.cmd("SESSION BEGIN %d %s" % (c, phase.upper())), "SESSION BEGIN")
    vinc, outs = [], []
    for dbm in SESSION_DBM:
        if ctx["sim"]:
            ctx["gen"].route("J701", dbm_to_vpk(dbm))
        gen.set(f_hz, dbm + ctx["pad_db"], "Plane P should read %+.1f dBm." % dbm)
        r = must(board.cmd("SESSION POINT %.2f 1000" % dbm, timeout=meas_timeout(1000)), "SESSION POINT")
        vinc.append(r.kv["vinc"])
        outs.append(r.kv["out"])
        log.row(uid=ctx["uid"], proc="S-" + phase.upper(), carrier=c, freq_hz=f_hz, gen_dbm="%.2f" % dbm, x_v=r.kv["vinc"],
                out_v=r.kv["out"], std_v=r.kv["std"], n=r.kv["n"], ovl=r.kv["ovl"])
        print("  %+5.1f dBm  out %.6f V" % (dbm, r.kv["out"]))
    gen.off()
    r = must(board.cmd("SESSION END"), "SESSION END")
    g_host = cal_session_gain(float(rec["j701slope"]), float(rec["j701int"]), vinc, outs)
    g = float(r.kv["g"])
    print("  g = %.5f (%+.3f dB)  %s   host g_raw %.5f" % (g, db(g), "PASS" if r.kv.get("pass") else "OUTSIDE +-0.1 dB", g_host))
    if r.kv.get("model"):
        print("  note: the board has no bench calibration for this carrier (model record): g is relative to the model")
    if phase.lower() == "post" and "drift_db" in r.kv:
        print("  session drift g_post/g_pre = %+.3f dB  %s" % (r.kv["drift_db"], "FLAG (> 0.3 dB)" if r.kv.get("flag") else "ok"))
    log.row(uid=ctx["uid"], proc="S-" + phase.upper(), carrier=c, freq_hz=f_hz, note="g=%.6f g_db=%.4f host_g=%.6f" % (g, db(g), g_host))
    return g


def offline_fit(path, c, run=None):
    """Fits one run of a CSV log (default: the last run that has A or B points for carrier c)."""
    a, b = [], []
    with open(path, newline="") as f:
        rows = [r for r in csv.DictReader(f)
                if r["carrier"] != "" and int(r["carrier"]) == c and r["proc"] in ("A", "B")]
    runs = []
    for r in rows:
        if r.get("run") not in runs:
            runs.append(r.get("run"))
    if run is None and runs:
        run = runs[-1]
    print("runs in %s for carrier %d: %s; using %s" % (path, c, ", ".join(str(x) for x in runs), run))
    for row in rows:
        if run != "all" and row.get("run") != run:
            continue
        p = {"out": float(row["out_v"]), "held": int(row["held"] or 0), "ovl": int(row["ovl"] or 0),
             "t": float(row["tmp117_c"]) if row["tmp117_c"] not in ("", "nan") else 25.0}
        if row["proc"] == "A":
            p["v"] = float(row["x_v"])
            a.append(p)
        else:
            p["vinc"] = float(row["x_v"])
            b.append(p)
    print("offline fit, carrier %d: %d A points, %d B points" % (c, len(a), len(b)))
    fits = host_fits(a, b, {})
    print_fits(fits)
    return fits


def lut_crc(path, out_path=None):
    """Appends (or replaces) the CRC line of a per-board .lut file (docs/CALIBRATION_02_WORKFLOW_AND_USB.md s6.3):
    CRC-32 (IEEE, zlib.crc32) of every byte before the 'CRC' line."""
    import zlib
    with open(path, "rb") as f:
        lines = f.read().replace(b"\r\n", b"\n").split(b"\n")
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip().upper().startswith(b"CRC"):
        lines.pop()
    body = b"\n".join(lines) + b"\n"
    if not body.startswith(b"RFVDLUT 1"):
        raise SystemExit("the first line must be 'RFVDLUT 1'")
    crc = zlib.crc32(body)
    data = body + (b"CRC %08X" % crc) + b"\n"
    with open(out_path or path, "wb") as f:
        f.write(data)
    print("CRC %08X written to %s (%d bytes); copy it to /RFVD/CAL/<uid>.lut" % (crc, out_path or path, len(data)))


# --------------------------------------------------------------------------- main
def build_parser():
    p = argparse.ArgumentParser(description="RFVD SENSOR-D Rev6 bench calibration (Procedures A/B, J701 session check).",
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog="Protocol and method: RFVD_Rev6_Firmware/docs/CALIBRATION_02_WORKFLOW_AND_USB.md. Carriers: 0 1T5, 1 MITS64, 2 3T, 3 MITS128, 4 2T89.")
    p.add_argument("--port", help="CDC serial port (COM7, /dev/ttyACM0)")
    p.add_argument("--dry-run", action="store_true", help="simulate the board, generator and meter (no hardware)")
    p.add_argument("--seed", type=int, default=1, help="dry-run random seed")
    p.add_argument("--visa", help="pyvisa resource of an SCPI generator (otherwise the operator sets it)")
    p.add_argument("--log", help="CSV log file (appended)")
    p.add_argument("--timeout", type=float, default=5.0, help="reply timeout for quick commands, s")
    p.add_argument("--chain-gain-db", type=float, default=36.0, help="Procedure A: generator to tee node gain (amp + pads), dB")
    p.add_argument("--a30-db", type=float, default=30.0, help="Procedure A: attenuation between the tee and the sensor, dB")
    p.add_argument("--adapter-factor", type=float, default=1.0, help="Procedure A: |V_J702 / V_node| from the adapter line equation")
    p.add_argument("--pad-db", type=float, default=10.0, help="Procedure B/session: pad between generator and plane P, dB")
    p.add_argument("--set-rtc", action="store_true", help="set the board clock from this PC first")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="identity, status and temperatures")
    sub.add_parser("selftest", help="run the board self-test")
    sh = sub.add_parser("shell", help="type protocol commands by hand")
    sh.add_argument("--quiet-log", action="store_true", help="send LOG OFF first")
    for name in ("proc-a", "proc-b", "calibrate"):
        q = sub.add_parser(name, help={"proc-a": "Procedure A only", "proc-b": "Procedure B only",
                                       "calibrate": "Procedure A, then B, fit, write the record"}[name])
        q.add_argument("--carrier", type=carrier_index, required=True)
        q.add_argument("--window", type=int, default=500, help="averaging window per level, ms")
        q.add_argument("--a-levels", type=int, default=16, help="Procedure A: number of log-spaced levels")
        q.add_argument("--a-vmin", type=float, default=0.1)
        q.add_argument("--a-vmax", type=float, default=18.0, help="up to the AD7380 full-scale point (model 18.5 / 21.2 V)")
        q.add_argument("--b-dbm", default="-5:20:3", help="Procedure B levels start:stop:step dBm, stop <= +20 (write --b-dbm=-5:20:3)")
        q.add_argument("--no-up-down", action="store_true", help="one sweep only (default: up then down)")
        q.add_argument("--save", action="store_true", help="REC SAVE at the end (calibrate)")
    s = sub.add_parser("session", help="J701 gain check before/after a scan (+5/+10/+17 dBm)")
    s.add_argument("--carrier", type=carrier_index, required=True)
    s.add_argument("--phase", choices=["pre", "post"], default="pre")
    m = sub.add_parser("mate", help="count one U.FL mating")
    m.add_argument("connector", choices=["J701", "J702"])
    f = sub.add_parser("fit", help="fit a CSV log offline (no board)")
    f.add_argument("--csv", required=True)
    f.add_argument("--carrier", type=carrier_index, required=True)
    f.add_argument("--run", help="run id from the CSV 'run' column, or 'all' (default: the last run)")
    lc = sub.add_parser("lut-crc", help="add the CRC line to a per-board .lut file (no board)")
    lc.add_argument("file")
    lc.add_argument("--out", help="write here instead of in place")
    s.add_argument("--sim-drift-db", type=float, default=0.05, help="dry-run: detector gain drift since the bench calibration")
    return p


def b_levels(spec):
    a, b, s = (float(x) for x in spec.split(":"))
    out, v = [], a
    while v <= b + 1e-9:
        out.append(round(v, 3))
        v += s
    if out and max(out) > J701_MAX_DBM:
        raise SystemExit("Procedure B levels above +20 dBm are not allowed")
    return out


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "lut-crc":
        lut_crc(args.file, args.out)
        return 0
    if args.cmd == "fit":
        offline_fit(args.csv, args.carrier, args.run)
        return 0
    if not args.dry_run and not args.port:
        raise SystemExit("give --port, or --dry-run")
    op = Operator(auto=args.dry_run)
    boardlog = open(args.log + ".board.txt", "a") if args.log else None
    if args.dry_run:
        board = SimBoard(args.seed)
        gen = SimGen(board)
    else:
        board = SerialBoard(args.port, args.timeout, boardlog)
        gen = ScpiGen(args.visa) if args.visa else ManualGen(op)
    log = CsvLog(args.log)
    try:
        r = must(board.cmd("ID?"), "ID?")
        if int(r.kv.get("proto", 0)) != PROTO:
            raise SystemExit("board protocol %s, tool expects %d" % (r.kv.get("proto"), PROTO))
        uid = r.kv.get("uid", "?")
        print("board %s fw %s uid %s" % (r.kv.get("board"), r.kv.get("fw"), uid))
        ctx = {"board": board, "gen": gen, "op": op, "log": log, "uid": uid, "sim": args.dry_run,
               "chain_gain_db": args.chain_gain_db, "a30_db": args.a30_db, "adapter_factor": args.adapter_factor,
               "pad_db": args.pad_db}
        if args.set_rtc:
            must(board.cmd("RTC %d" % rtc_now()), "RTC")
        if args.cmd == "info":
            for q in ("STATUS?", "TEMP?", "MATE?"):
                print(" ", board.cmd(q).final)
        elif args.cmd == "selftest":
            r = board.cmd("SELFTEST", timeout=60.0)
            for d in r.data:
                print("  ", d)
            print(" ", r.final)
        elif args.cmd == "shell":
            if args.quiet_log:
                board.cmd("LOG OFF")
            print("type protocol commands (HELP lists them), empty line to quit")
            while True:
                line = input("rfvd> ").strip()
                if not line:
                    break
                r = board.cmd(line, timeout=30.0)
                for d in r.data:
                    print("*", d)
                print(r.final)
        elif args.cmd == "mate":
            r = must(board.cmd("MATE %s" % args.connector), "MATE")
            print(" ", r.final)
            if int(r.kv.get("count", 0)) >= UFL_RATED:
                print("  WARNING: %s is past its %d-cycle rating: replace the connector or the board" % (args.connector, UFL_RATED))
        elif args.cmd == "session":
            if args.dry_run:
                board.preset_calibrated(args.sim_drift_db)
            run_session(ctx, args.carrier, args.phase)
        else:
            c = args.carrier
            must(board.cmd("CARRIER %d" % c), "CARRIER")
            t = must(board.cmd("TEMP?"), "TEMP?").kv
            print("board TMP117 %.2f C (warm up 30-35 min in RECORD mode before Procedure A)" % float(t.get("tmp117", float("nan"))))
            a_pts = b_pts = []
            up_down = not args.no_up_down
            if args.cmd in ("proc-a", "calibrate"):
                a_pts = proc_a(ctx, c, log_levels(args.a_vmin, args.a_vmax, args.a_levels), args.window, up_down)
                ra = board.cmd("PROCA FIT %d" % c)
                print("  firmware:", ra.final)
            if args.cmd in ("proc-b", "calibrate"):
                b_pts = proc_b(ctx, c, b_levels(args.b_dbm), args.window, up_down)
                rb = board.cmd("PROCB FIT %d" % c)
                print("  firmware:", rb.final)
            rec_c = read_rec(board)["c"][c]
            fits = host_fits(a_pts, b_pts, rec_c)
            print("\n== Fits (CAL-1 math, host)")
            print_fits(fits)
            if a_pts and ra.ok:
                compare("A", fits["A"], ra.kv, [("slope", "slope"), ("intercept", "int")])
            if b_pts and rb.ok:
                compare("B", fits["B"], rb.kv, [("slope", "j701slope"), ("intercept", "j701int"), ("k", "k")])
            if args.cmd == "calibrate":
                write_record(ctx, c, fits, args.save)
                if args.dry_run:
                    tc = board.true[c]
                    print("  [dry-run] true slope %.6g, fitted %.6g (%+.3f %%); true K %.5f, fitted %.5f (%+.3f %%)"
                          % (tc["s"], fits["A"]["slope"], 100 * (fits["A"]["slope"] / tc["s"] - 1), tc["k"],
                             fits["B"]["k"], 100 * (fits["B"]["k"] / tc["k"] - 1)))
        return 0
    except BoardError as e:
        print("error:", e, file=sys.stderr)
        return 2
    finally:
        log.close()
        if boardlog:
            boardlog.close()
        board.close()


if __name__ == "__main__":
    sys.exit(main())
