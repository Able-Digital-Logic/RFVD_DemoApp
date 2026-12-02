"""Calibration arithmetic for the display. The model values, the line fit and its pass rule are the kit's
(rfvd_analysis / rfvd_cal); this module only pairs the steps found in a recording with the levels typed
for it. A recording does not store the generator frequency, the levels or the meter readings: they come
from the levels file that the operator fills in from the experiment card."""
import json
import os

CARRIER_NAME = {"64": "63.87 MHz (1.5 T)", "128": "127.73 MHz (3 T)"}


def default_levels(kit):
    """A starting point from the kit's own level list (E12: -4 dBm in 3 dB steps). Not confirmed."""
    lv = kit.ra.level_list(17.0)
    return {"confirmed": False, "port": "J701", "level_known_from": "generator setting", "pad_db": 0.0,
            "warmup_min": "", "note": "",
            "runs": [{"carrier": "64", "levels_dbm": lv, "meter_dbm": []},
                     {"carrier": "128", "levels_dbm": lv, "meter_dbm": []}]}


def levels_path(data_dir, rec_name):
    return os.path.join(data_dir, "levels_%s.json" % rec_name)


def load_levels(data_dir, rec_name, kit):
    p = levels_path(data_dir, rec_name)
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg.setdefault("confirmed", True)
        return cfg
    return default_levels(kit)


def save_levels(data_dir, rec_name, cfg):
    os.makedirs(data_dir, exist_ok=True)
    with open(levels_path(data_dir, rec_name), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)


def level_vpk(kit, run_cfg, i, cfg):
    """Volts peak at the port for level i: from the meter reading (plus the pad) when there is one,
    else from the generator setting into 50 ohm."""
    meter = run_cfg.get("meter_dbm") or []
    if i < len(meter) and meter[i] not in (None, ""):
        return kit.rc.dbm_to_vpk(float(meter[i]) + float(cfg.get("pad_db") or 0.0)), "meter"
    return kit.rc.dbm_to_vpk(float(run_cfg["levels_dbm"][i])), "setting"


def model_rise(kit, port, carrier, v_pk):
    ra = kit.ra
    if port == "J702":
        return ra.model_slope_j702(carrier) * v_pk + ra.DET_OFFSET - ra.DET_ZERO
    return ra.model_rise_j701(carrier, v_pk)


def pair_runs(kit, runs, cfg):
    """Pairs the runs of steps with the typed levels. The highest step goes with the highest level, and so
    on down: low levels that make no visible step are listed as not resolved.
    Returns a list of dicts: carrier, points [dict(dbm, v, rise, t0, t1, known)], unresolved [dbm], extra."""
    out = []
    for i, run in enumerate(runs):
        if i >= len(cfg.get("runs", [])):
            out.append({"carrier": None, "points": [], "unresolved": [], "extra": len(run)})
            continue
        rc = cfg["runs"][i]
        lv = [float(x) for x in rc.get("levels_dbm", [])]
        n, m = len(run), len(lv)
        k = min(n, m)
        pts = []
        for j in range(k):
            li, si = m - k + j, n - k + j
            v, known = level_vpk(kit, rc, li, cfg)
            s = run[si]
            pts.append({"dbm": lv[li], "v": v, "rise": s["rise"], "t0": s["t0"], "t1": s["t1"], "known": known})
        out.append({"carrier": rc.get("carrier", "64"), "points": pts, "unresolved": lv[:m - k], "extra": max(0, n - m)})
    return out


def fit(kit, pts):
    """The kit's line fit (every other point held out, the firmware's pass rule) or None with too few points."""
    if len(pts) < 3:
        return None
    try:
        return kit.ra.fit_line([p["v"] for p in pts], [p["rise"] for p in pts])
    except Exception as e:
        return {"error": str(e)}
