"""Numbers from recordings and from typed levels: noise, level steps, straight-line fits, path ratio.
Standard library only. The fit and its pass rule are those of tools/rfvd_cal.py (a port of the
firmware's calibration math), so the PC and the firmware judge a calibration the same way.

Model values (hardware design document, revision 3; none is a measurement):
  carrier      V at detector input per V at J702A   per V incident at J701A   path ratio K
  63.87 MHz    0.09295                              0.08532                   1.0894
  127.73 MHz   0.08100                              0.07626                   1.0621
  detector: X = VENV - EREF = 1.004 * V_peak(detector input) - 5 mV
"""
import math

import rfvd_cal as rc
import rfvd_session as rs

CARRIERS = {
    "64": {"name": "63.87 MHz", "hz": 63.87e6, "t_probe": 0.09295, "g_j701": 0.08532, "k_inc": 1.0894},
    "128": {"name": "127.73 MHz", "hz": 127.73e6, "t_probe": 0.08100, "g_j701": 0.07626, "k_inc": 1.0621},
}
DET_SLOPE, DET_OFFSET = 1.004, -0.005
DET_ZERO = 0.002                       # VENV - EREF with no signal (data sheet figure used by the project's detector model)
K_VMIN, K_VMAX = 0.3, 2.8              # the firmware and the project take K from J702 levels in this range only
J701_ROUTINE_MAX_DBM, J701_ABS_MAX_DBM = 17.0, 20.0
NOISE_MODEL_UV = (65.3, 99.9)          # per sample, referred to X: no carrier 65.3-81.0, with carrier 69.5-99.9
NOISE_INVESTIGATE_UV = 199.8           # project plan, test M1


def model_slope_j701(c):
    return DET_SLOPE * CARRIERS[c]["g_j701"]          # X per volt peak incident at J701A


def model_slope_j702(c):
    return DET_SLOPE * CARRIERS[c]["t_probe"]         # X per volt peak at the J702A plane


def dbm_to_vpk(dbm):
    return rc.dbm_to_vpk(dbm)


def model_rise_j701(c, v_pk):
    """Rise of X above its RF-off value for an amplitude at J701, by the project's detector model (V)."""
    return model_slope_j701(c) * v_pk + DET_OFFSET - DET_ZERO


def level_list(gen_max_dbm, lo=-4.0, step=3.0, cap=J701_ROUTINE_MAX_DBM):
    """Generator settings from `lo` upward in `step` dB, ending at the smaller of the generator's maximum and the cap."""
    top = math.floor(min(gen_max_dbm, cap) * 10.0 + 1e-6) / 10.0      # never rounded up: a level above the generator's maximum cannot be set
    out, v = [], lo
    while v <= top + 1e-9:
        out.append(round(v, 1))
        v += step
    if out and top - out[-1] >= 1.0:
        out.append(round(top, 1))
    return out


# ---------------------------------------------------------------- noise and integrity of one recording
def noise_report(sess, k=rs.K_NOMINAL, windows=4, seconds=0.2):
    chk = sess.check()
    dur = chk["seconds"]
    stds, means = [], []
    for i in range(windows):
        t0 = 0.5 + i * max(0.0, (dur - 1.5)) / max(1, windows - 1) if dur > 2.0 else 0.1
        x = sess.samples(k=k, t0=t0, seconds=min(seconds, max(0.05, dur / 4)))
        if len(x) > 100:
            m, s = rs.mean_std(x)
            means.append(m)
            stds.append(s)
    bk = sess.buckets(k=k, t_max=min(dur, 30.0))
    a_mean = sum(bk["a"]) / len(bk["a"]) if len(bk["a"]) else float("nan")
    x_mean = sum(bk["mean"]) / len(bk["mean"]) if len(bk["mean"]) else float("nan")
    bm, bs = rs.mean_std(bk["mean"])
    return {"check": chk, "noise_uv": (sum(stds) / len(stds) * 1e6) if stds else float("nan"),
            "noise_uv_each": [s * 1e6 for s in stds], "x0_mv": x_mean * 1e3, "eref_v": -a_mean,
            "bucket_noise_uv": bs * 1e6, "buckets": bk}


# ---------------------------------------------------------------- level steps (calibration recordings)
class StepError(Exception):
    pass


ZERO_AGREE = 0.0005        # V: the stretch near the RF-off value before a run may lie this far from the start without a question


def stretches_text(plateaus, x0):
    return "; ".join("%.1f to %.1f s: %+.2f mV" % (p["t0"], p["t1"], (p["mean"] - x0) * 1e3) for p in plateaus[:40])


def split_series(plateaus, n_levels, zero_tols=(0.0005, 0.001, 0.002, 0.004), confirm=None):
    """As _split_once, with the RF-off window widened step by step: the zero moves a little while the board warms up,
    and a window that is too narrow would then cut a run of levels in two. The first window that gives whole runs is taken."""
    first = None
    for tol in zero_tols:
        try:
            return _split_once(plateaus, n_levels, tol, confirm)
        except StepError as e:
            first = first or e
    raise first


def _split_once(plateaus, n_levels, zero_tol, confirm=None):
    """A recording made as: RF off, level 1 ... level n, RF off, level 1 ... level n, (RF off).
    Returns (x0, [series]) where each series is a list of n plateaus. The RF-off stretches separate the series.
    Every level is counted from x0, the first stretch of the recording. The stretch near the RF-off value just before a
    run can lie somewhere else: the zero has moved, or it is no RF-off stretch at all (a first level set too low and then
    put right, RF only turned down). Nothing in the data tells the two apart. So when that stretch lies more than
    ZERO_AGREE from x0, confirm(which run, the stretches as text) is asked: True means that RF was off during the whole
    pause before that run, and the run is then counted from that stretch. Without confirm, or on False, nothing changes.
    The plateaus come back as copies: 'mean' referred to x0, 'zero_seen' (that stretch minus x0), 'zero_shift' (what was
    taken off: zero_seen after a yes, else 0) and 'zero_asked' (None if nothing was asked, else the answer)."""
    if not plateaus:
        raise StepError("no steady stretch found in the recording")
    x0 = plateaus[0]["mean"]
    groups, cur, zeros, gap = [], [], [], [plateaus[0]]
    for p in plateaus[1:]:
        if abs(p["mean"] - x0) <= zero_tol:
            if cur:
                groups.append(cur)
                cur, gap = [], []
            gap.append(p)                                    # the stretches near the RF-off value since the last run
        else:
            if not cur:
                zeros.append(list(gap))
            cur.append(p)
    if cur:
        groups.append(cur)
    bad = [len(g) for g in groups if len(g) != n_levels]
    if bad or not groups:
        raise StepError("expected %d levels per carrier, found %s. The first steady stretch must be RF off, every level must be held "
                        "at least 3 s, and RF must be off for 5 s between the two carriers. A response much weaker than designed (a generator set "
                        "in volts or for a high-impedance load, a loose cable) also loses the lowest levels, and so does a reading with RF off that moves by more than 4 mV between the runs "
                        "(a board that is still warming up: let it warm up and record again). Steady stretches found, as the rise above "
                        "the first one: %s" % (n_levels, [len(g) for g in groups] or "none", stretches_text(plateaus, x0)))
    for g in groups:
        if any(g[i + 1]["mean"] <= g[i]["mean"] for i in range(len(g) - 1)):
            raise StepError("the levels of one carrier do not rise step by step; set them from the lowest to the highest")
    out = []
    for n, (g, zs) in enumerate(zip(groups, zeros)):
        seen, shift, asked = zs[-1]["mean"] - x0, 0.0, None
        if abs(seen) > ZERO_AGREE and confirm is not None:
            which = "first" if n == 0 else "second" if n == 1 else "next"
            asked = bool(confirm(which, "; ".join("%+.2f mV for %.1f s" % ((z["mean"] - x0) * 1e3, z["t1"] - z["t0"]) for z in zs)))
            if asked:
                shift = seen
        out.append([dict(p, mean=p["mean"] - shift, zero_shift=shift, zero_seen=seen, zero_asked=asked) for p in g])
    return x0, out


def fit_line(x_volts, outs):
    """Straight line out = slope * x + intercept. Every other point is held out and judged afterwards
    (0.2 dB from 0.3 V up, 1 dB below: the firmware's rule)."""
    held = [bool(i % 2) for i in range(len(x_volts))]
    if len(x_volts) < 5:
        held = [False] * len(x_volts)
    fit = rc.cal_fit_linear(list(x_volts), list(outs), held)
    ok, hi, lo = rc.fit_pass(list(x_volts), list(outs), held, [0] * len(outs), fit)
    errs = [rc.db(max((o - fit["intercept"]) / (fit["slope"] * x), rc.CAL_ERR_RATIO_FLOOR)) if x > 0 else 0.0 for x, o in zip(x_volts, outs)]
    fit.update(held=held, pass_rule=bool(ok) if any(held) else None, held_hi_db=hi, held_lo_db=lo, err_db=errs)
    return fit


def path_ratio(v_inc, out701, v_j702, out702):
    """K = V incident at J701A / V at J702A that give the same detector output, from the J702 levels between 0.3 and 2.8 V
    as the firmware does. Returns (K, spread in dB, number of levels used)."""
    pairs = [(v, o) for v, o in zip(v_j702, out702) if K_VMIN <= v <= K_VMAX]
    if not pairs:
        raise rc.FitError("no J702 level between %.1f and %.1f V" % (K_VMIN, K_VMAX))
    return rc.cal_k_from_substitution(list(v_inc), list(out701), [p[0] for p in pairs], [p[1] for p in pairs])


def v_j702_from_power(reading_dbm, pad_db):
    """Volts peak at the J702A plane from the power meter on the other arm of the tee, behind a pad."""
    return rc.dbm_to_vpk(reading_dbm + pad_db)


def db(r):
    return 20.0 * math.log10(r) if r > 0 else float("-inf")
