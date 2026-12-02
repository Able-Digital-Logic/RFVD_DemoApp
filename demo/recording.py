"""One recording from the board's microSD card, read with the kit's reader (rfvd_session).

What this module adds for the display: a 10 ms trace, the temperatures against time, a noise
summary (with the even/odd sample offset found on the first real recording), and the level steps.
Nothing here changes the recording. A small cache (a few hundred kB) is kept in the app's folder 'cache'.
"""
import hashlib
import json
import math
import os

import numpy as np

TRACE_STEP_S = 0.01            # one trace point per 10 ms
NOISE_WINDOW_S = 0.25          # each noise window
NOISE_MODEL_BAND_UV = (65.3, 81.0)   # project plan, test M1, no carrier (kit: rfvd_analysis.NOISE_MODEL_UV)
NOISE_INVESTIGATE_UV = 199.8         # project plan, test M1


def _segments(path):
    if os.path.isfile(path):
        return [path]
    return sorted(os.path.join(path, f) for f in os.listdir(path) if f.upper().startswith("SEG") and f.upper().endswith(".RFV"))


def recording_key(path):
    h = hashlib.sha1()
    for p in _segments(path):
        st = os.stat(p)
        h.update(("%s|%d|%d;" % (os.path.basename(p), st.st_size, int(st.st_mtime))).encode())
    return h.hexdigest()[:16]


def recording_name(path, meta=None):
    """The session folder name (start time on the board's clock), or a name built from the META block."""
    base = os.path.basename(os.path.normpath(path if os.path.isdir(path) else os.path.dirname(path)))
    if base[:8].isdigit() and "_" in base:
        return base
    if meta is not None:
        s = int(meta.get("start_rtc_seconds", 0))
        return "20000101_%02d%02d%02d" % ((s // 3600) % 24, (s // 60) % 60, s % 60)
    return base


def find_recordings(roots, kit):
    """Every recording folder (a folder with SEGnnnn.RFV files) under the given folders, newest name first.
    Each: dict(name, path, bytes, segments). The name is the folder name, or built from the META block."""
    seen, out = set(), []
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for d, dirs, files in os.walk(root, followlinks=True):
            dirs.sort()
            segs = [f for f in files if f.upper().startswith("SEG") and f.upper().endswith(".RFV")]
            real = os.path.realpath(d)
            if not segs or real in seen:
                continue
            seen.add(real)
            meta = None
            try:
                with open(os.path.join(d, sorted(segs)[0]), "rb") as fh:
                    b = fh.read(kit.rr.BLOCK)
                h, why = kit.rr.check_block(b)
                if why is None and h[2] == kit.rr.BLK_META:
                    meta = kit.rr.parse_meta(b)
            except (OSError, Exception):
                meta = None
            out.append({"name": recording_name(d, meta), "path": d, "segments": len(segs),
                        "bytes": sum(os.path.getsize(os.path.join(d, f)) for f in segs)})
    out.sort(key=lambda r: r["name"], reverse=True)
    return out


class Recording:
    def __init__(self, kit, path, cache_dir):
        self.kit, self.path, self.cache_dir = kit, os.path.abspath(path), cache_dir
        self.segments = _segments(self.path)
        if not self.segments:
            raise ValueError("no SEGnnnn.RFV file in %s" % path)
        self.size_bytes = sum(os.path.getsize(p) for p in self.segments)
        self.key = recording_key(self.path)
        self.loaded = False

    # ------------------------------------------------------------------ loading
    def load(self, progress=None):
        cache = os.path.join(self.cache_dir, "rec_%s.npz" % self.key)
        if os.path.isfile(cache):
            try:
                self._from_cache(cache)
                self.loaded = True
                return self
            except Exception:
                pass
        rs = self.kit.rs
        sess = rs.Session(self.path, progress=progress)
        self.meta = dict(sess.meta)
        self.fs = sess.fs
        self.check = sess.check()
        self.events = sess.events()
        self.hk = sess.housekeeping()
        bk = sess.buckets()
        t = np.asarray(bk["t"], dtype=np.float64)
        x = np.asarray(bk["mean"], dtype=np.float64)
        lo = np.asarray(bk["lo"], dtype=np.float64)
        hi = np.asarray(bk["hi"], dtype=np.float64)
        a = np.asarray(bk["a"], dtype=np.float64)
        self.eref_v = float(-a.mean()) if len(a) else float("nan")
        # 10 ms trace: mean of the bucket means, lowest and highest sample
        dt = (t[-1] - t[0]) / max(1, len(t) - 1) if len(t) > 1 else TRACE_STEP_S
        g = max(1, int(round(TRACE_STEP_S / dt)))
        n = (len(t) // g) * g
        self.t = t[:n].reshape(-1, g).mean(1)
        self.x = x[:n].reshape(-1, g).mean(1)
        self.xlo = lo[:n].reshape(-1, g).min(1)
        self.xhi = hi[:n].reshape(-1, g).max(1)
        self.noise = self._noise(sess)
        self.raw_example = list(sess.samples(t0=self._quiet_time(), seconds=200.0 / self.fs))
        self.loaded = True
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            self._to_cache(cache)
        except OSError:
            pass
        return self

    def _quiet_time(self):
        """A time early in the recording (RF is off there in every card of the kit)."""
        return min(2.0, 0.2 * self.check["seconds"])

    def _noise(self, sess):
        """Per-sample noise in a few windows of the first RF-off stretch, with and without the even/odd offset."""
        dur = self.check["seconds"]
        t_end = min(dur - NOISE_WINDOW_S, max(1.0, 0.25 * dur))
        starts = [0.5 + i * (t_end - 0.5) / 3.0 for i in range(4)] if t_end > 1.0 else [0.1]
        rows = []
        for t0 in starts:
            v = np.asarray(sess.samples(t0=t0, seconds=NOISE_WINDOW_S), dtype=np.float64)
            if len(v) < 1000:
                continue
            v = v[: (len(v) // 2) * 2]
            ev, od = v[0::2], v[1::2]
            r = v.copy()
            r[0::2] -= ev.mean()
            r[1::2] -= od.mean()
            rows.append({"t0": t0, "std_uv": v.std() * 1e6, "offset_uv": (ev.mean() - od.mean()) * 1e6,
                         "std_wo_offset_uv": r.std() * 1e6})
        if not rows:
            return {}
        avg = lambda k: float(np.mean([r[k] for r in rows]))
        # 1 ms means: noise of the trace a person sees
        return {"windows": rows, "std_uv": avg("std_uv"), "offset_uv": avg("offset_uv"),
                "std_wo_offset_uv": avg("std_wo_offset_uv"), "model_band_uv": NOISE_MODEL_BAND_UV,
                "investigate_uv": NOISE_INVESTIGATE_UV}

    # ------------------------------------------------------------------ cache
    def _to_cache(self, path):
        info = {"meta": self.meta, "fs": self.fs, "check": self.check, "events": self.events, "hk": self.hk,
                "eref_v": self.eref_v, "noise": self.noise, "raw_example": self.raw_example}
        np.savez_compressed(path, t=self.t.astype(np.float32), x=self.x.astype(np.float32),
                            xlo=self.xlo.astype(np.float32), xhi=self.xhi.astype(np.float32),
                            info=np.array(json.dumps(info)))

    def _from_cache(self, path):
        d = np.load(path, allow_pickle=False)
        info = json.loads(str(d["info"]))
        self.t, self.x = d["t"].astype(np.float64), d["x"].astype(np.float64)
        self.xlo, self.xhi = d["xlo"].astype(np.float64), d["xhi"].astype(np.float64)
        for k, v in info.items():
            setattr(self, k, v)

    # ------------------------------------------------------------------ derived values
    @property
    def name(self):
        return recording_name(self.path, getattr(self, "meta", None))

    @property
    def carrier_text(self):
        rr = self.kit.rr
        c = int(self.meta.get("carrier", 0))
        return rr.CARRIERS[c] if 0 <= c < len(rr.CARRIERS) else "carrier %d" % c

    def hk_series(self):
        """Housekeeping as arrays against seconds from the start of the recording."""
        if not self.hk:
            return {}
        t0 = float(self.meta.get("start_rtc_seconds", self.hk[0]["rtc"]))
        out = {"t": np.array([h["rtc"] - t0 for h in self.hk], dtype=float)}
        for k in ("tmp117_c", "sht40_c", "rh", "mcu_c", "vbat_mv", "vsys_mv", "v5a_mv", "soc_pct", "power_mode"):
            out[k] = np.array([h[k] for h in self.hk], dtype=float)
        return out

    def zero_mv(self):
        n = max(1, int(round(3.0 / TRACE_STEP_S)))
        return float(np.mean(self.x[:n]) * 1e3)

    # ------------------------------------------------------------------ level steps
    def steps(self, sensitivity_uv=40.0, min_seconds=2.0):
        """Steady stretches (kit: rfvd_session.plateaus) and their grouping into runs.

        A stretch is RF off when it lies within `sensitivity_uv` of the last RF-off stretch (the zero is
        followed, because it moves a little while the board warms up). Every other stretch belongs to
        the run that follows the last RF-off stretch. Each level is counted from the RF-off stretch just
        before its run. Returns {"stretches": [...], "runs": [[stretch, ...], ...]}."""
        rs = self.kit.rs
        bk = {"t": self.t, "mean": self.x}
        tol = sensitivity_uv * 1e-6
        pl = rs.plateaus(bk, min_seconds=min_seconds, tol_abs=tol, tol_rel=0.0, settle=0.3)
        stretches, runs = [], []
        if not pl:
            return {"stretches": stretches, "runs": runs}
        zero = pl[0]["mean"]
        cur = None
        for i, p in enumerate(pl):
            # RF only raises X: a stretch that is not clearly above the zero, or that drops below the
            # level before it in the same run, is RF off.
            off = i == 0 or p["mean"] - zero <= tol or (cur is not None and p["mean"] < cur[-1]["mean"] - tol)
            if not off and cur and abs(p["mean"] - cur[-1]["mean"]) <= tol:
                last = cur[-1]                                  # the same level, split by a short disturbance
                w0, w1 = last["t1"] - last["t0"], p["t1"] - p["t0"]
                last["mean"] = (last["mean"] * w0 + p["mean"] * w1) / max(1e-9, w0 + w1)
                last["t1"] = p["t1"]
                last["rise"] = last["mean"] - last["zero"]
                continue
            q = dict(p, rf_off=off, zero=zero)
            if off:
                zero = p["mean"]
                q["zero"] = zero
                if cur:
                    runs.append(cur)
                cur = None
            else:
                q["rise"] = p["mean"] - zero
                if cur is None:
                    cur = []
                cur.append(q)
            stretches.append(q)
        if cur:
            runs.append(cur)
        return {"stretches": stretches, "runs": runs}


def fmt_seconds(s):
    s = int(round(s))
    return "%d:%02d" % (s // 60, s % 60) if s >= 60 else "%d s" % s


def ok_text(value, good):
    return ("PASS" if good else "CHECK"), value


def size_text(n):
    for unit in ("B", "kB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return ("%.0f %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1000.0
    return str(n)


def db(v):
    return 20.0 * math.log10(v) if v > 0 else float("-inf")
