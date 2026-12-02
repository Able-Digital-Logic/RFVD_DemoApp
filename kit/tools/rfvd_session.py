"""Turns a recording from the microSD card into numbers and curves. Standard library only.

A recording holds the raw codes of the two AD7380 channels for every sample:
    A = -EREF_BUF                 (the detector's reference)
    B =  EREF_BUF - k * VENV_BUF  (the reference minus the divided envelope), k = R1008 / (R1006 + R1008)
The quantity the calibration uses is the envelope above the reference:
    X = VENV_BUF - EREF_BUF = A * (1 - 1/k) - B / k
The files are read block by block and never held in memory as a whole (a ten-minute recording is
1.9 GB). Every block is checked with the rules of tools/rfvd_read.py (magic, version, type, item
count, CRC-32, sequence), and the sample numbering is followed across blocks. X is formed in buckets
of 73 samples (about 100 microseconds; 4088 samples per block = 56 buckets); long recordings use
larger buckets so that the curve stays below about 400 000 points.
  check(...)      block problems, missing samples, flags, events
  buckets(...)    time, mean, lowest and highest X of every bucket
  samples(...)    every sample of a short window (noise)
  plateaus(...)   the steady levels of a staircase recording (calibration)
  to_volts(...)   X to volts at the J702A plane with a straight-line calibration
"""
import math
import os
import sys
from array import array

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rfvd_read as rr                                             # noqa: E402

K_NOMINAL = 330.0 / 430.0
BUCKET = 73
PAIRS_PER_BLOCK = rr.PAYLOAD // 4                                   # 4088
MAX_BUCKETS = 400000
FLAG_NAMES = {0: "at the hardware ceiling", 1: "MCU ADC clipped", 2: "ADC checksum error", 3: "samples lost before this block",
              4: "MCU ADC stream missing", 5: "ADC frame slip"}
assert sys.byteorder == "little", "this reader assumes a little-endian PC"
assert PAIRS_PER_BLOCK == 56 * BUCKET


class Session:
    """One recording folder (<card>/RFVD/REC/<name>) or one SEGnnnn.RFV file.
    progress: optional function(fraction 0..1) called while the files are read."""

    def __init__(self, path, journal=None, progress=None):
        self.path, self.progress = path, progress
        self.files = []                                             # (segment path, number of blocks to read)
        for sp in rr.find_segments([path]):
            limit = os.path.getsize(sp) // rr.BLOCK
            j = rr.read_journal(journal or rr.default_journal(sp))
            sess = os.path.basename(os.path.dirname(os.path.abspath(sp)))
            if j is not None and j["session"] == sess:              # recording not closed: trust only the committed blocks
                try:
                    idx = int(os.path.basename(sp)[3:7])
                except ValueError:
                    idx = 0
                if idx == j["segment"]:
                    limit = min(limit, j["seg_blocks"])
                elif idx > j["segment"]:
                    limit = 0
            self.files.append((sp, limit))
        if not self.files:
            raise ValueError("no SEGnnnn.RFV file in %s" % path)
        self.meta = None
        for sp, limit in self.files:
            if limit < 1:
                continue
            with open(sp, "rb") as fh:
                b = fh.read(rr.BLOCK)
            h, why = rr.check_block(b)
            if why is None and h[2] == rr.BLK_META:
                self.meta = rr.parse_meta(b)
                break
        if self.meta is None:
            raise ValueError("no valid META block in %s" % path)
        m = self.meta
        self.fs = m["fs_num"] / float(m["fs_den"]) if m["fs_den"] else 0.0
        if not self.fs > 0:
            raise ValueError("the recording gives no sample rate")
        self.lsb = m["ad7380_lsb_volts"] or 76.294e-6
        self.start_index = m["start_index"]
        self.bytes = sum(n for _, n in self.files) * rr.BLOCK
        self._s = None

    # ---- one pass over the files ------------------------------------------------------------
    def _scan(self):
        if self._s is not None:
            return self._s
        total = max(1, sum(n for _, n in self.files))
        need = total * 56 / float(MAX_BUCKETS)
        per = next((d for d in (1, 2, 4, 7, 8, 14, 28, 56) if d >= need), 56) * BUCKET
        s = {"bucket": per, "t": array("d"), "am": array("d"), "bm": array("d"), "bmin": array("h"), "bmax": array("h"),
             "f_file": array("B"), "f_blk": array("I"), "f_first": array("Q"), "f_n": array("H"),
             "problems": [], "events": [], "hk": [], "flags": {}, "n_ext": 0, "samples": 0, "gaps": 0, "missing": 0}
        nxt, done = None, 0
        for fi, (sp, limit) in enumerate(self.files):
            meta_seq = None

            def judge(blk, idx):
                hh, w = rr.check_block(blk)
                if w is None and idx == 0 and hh[2] != rr.BLK_META:
                    w = "block 0 is not META"
                if w is None and idx > 0 and hh[2] == rr.BLK_META:
                    w = "META inside the segment"
                if w is None and idx > 0 and hh[3] != rr.expected_seq(meta_seq, idx):
                    w = "seq %d, expected %d" % (hh[3], rr.expected_seq(meta_seq, idx))
                return hh, w

            with open(sp, "rb") as fh:
                i, ahead = -1, None
                while i + 1 < limit:
                    i += 1
                    b = ahead if ahead is not None else fh.read(rr.BLOCK)
                    ahead = None
                    h, why = judge(b, i)
                    if why is not None:
                        nxt_b = fh.read(rr.BLOCK) if (i > 0 and i + 1 < limit) else b""
                        if len(nxt_b) == rr.BLOCK and judge(nxt_b, i + 1)[1] is None:
                            # one damaged block inside the data: report it and read on (its samples count as missing)
                            s["problems"].append("%s block %d: %s (skipped)" % (os.path.basename(sp), i, why))
                            ahead = nxt_b
                            continue
                        if not why.startswith("bad magic"):         # zero blocks after the data are the unused tail
                            s["problems"].append("%s block %d: %s" % (os.path.basename(sp), i, why))
                        break
                    if i == 0:
                        meta_seq = h[3]
                    typ, n, first = h[2], h[4], h[5]
                    if typ == rr.BLK_EXT:
                        s["n_ext"] += 1
                        s["samples"] += n
                        if nxt is not None and first != nxt:
                            s["gaps"] += 1
                            s["missing"] += max(0, first - nxt)
                        nxt = first + n
                        for bit in range(6):
                            if h[6] & (1 << bit):
                                s["flags"][bit] = s["flags"].get(bit, 0) + 1
                        s["f_file"].append(fi)
                        s["f_blk"].append(i)
                        s["f_first"].append(first)
                        s["f_n"].append(n)
                        mv = memoryview(b)[32:32 + 4 * n].cast("h")
                        a, bb = mv[0::2], mv[1::2]
                        q = 0
                        while q < n:
                            e = min(n, q + per)
                            cnt = e - q
                            seg = bb[q:e]
                            s["t"].append((first + q + cnt / 2.0 - self.start_index) / self.fs)
                            s["am"].append(sum(a[q:e]) / float(cnt))
                            s["bm"].append(sum(seg) / float(cnt))
                            s["bmin"].append(min(seg))
                            s["bmax"].append(max(seg))
                            q = e
                    elif typ == rr.BLK_EVT:
                        for si, rtc, t, _, arg in rr.EVT.iter_unpack(b[32:32 + rr.EVT.size * n]):
                            s["events"].append({"t": (si - self.start_index) / self.fs, "sample_index": si, "rtc": rtc,
                                                "type": t, "name": rr.EVENT_NAMES.get(t, "?"), "arg": arg})
                    elif typ == rr.BLK_HK:
                        for f in rr.HK.iter_unpack(b[32:32 + rr.HK.size * n]):
                            s["hk"].append({"rtc": f[0], "tmp117_c": f[1] / 100.0, "sht40_c": f[2] / 100.0, "rh": f[3] / 100.0,
                                            "mcu_c": f[4] / 100.0, "vbat_mv": f[5], "vsys_mv": f[6], "ibat_ma": f[7], "v5a_mv": f[8],
                                            "soc_pct": f[9], "power_mode": f[10]})
                    done += 1
                    if self.progress is not None and done % 2000 == 0:
                        self.progress(done / float(total))
        s["events"].sort(key=lambda e: e["sample_index"])
        if self.progress is not None:
            self.progress(1.0)
        self._s = s
        return s

    # ---- integrity -------------------------------------------------------------------------
    def check(self):
        """What a reader must know before trusting the numbers."""
        s = self._scan()
        ev = s["events"]
        return {"blocks_with_samples": s["n_ext"], "samples": s["samples"], "seconds": s["samples"] / self.fs,
                "gaps": s["gaps"], "missing_samples": s["missing"], "block_problems": list(s["problems"]),
                "flag_blocks": {FLAG_NAMES[b]: c for b, c in sorted(s["flags"].items())},
                "marks": sum(1 for e in ev if e["name"] == "MARK"),
                "ended_with_stop": any(e["name"] == "RECORD_STOP" for e in ev),
                "events": {n: sum(1 for e in ev if e["name"] == n) for n in sorted(set(e["name"] for e in ev))},
                "bucket_samples": s["bucket"]}

    def events(self):
        return list(self._scan()["events"])

    def housekeeping(self):
        return list(self._scan()["hk"])

    # ---- the envelope ----------------------------------------------------------------------
    def buckets(self, k=K_NOMINAL, t_max=None):
        """Arrays t (s from the start), mean, lowest and highest X (V) per bucket, and the mean of channel A (V)."""
        s = self._scan()
        ca, cb = (1.0 - 1.0 / k) * self.lsb, self.lsb / k
        n = len(s["t"])
        if t_max is not None:
            n = _bisect(s["t"], t_max)
        am, bm = s["am"], s["bm"]
        return {"t": s["t"][:n],
                "mean": array("d", (am[i] * ca - bm[i] * cb for i in range(n))),
                "lo": array("d", (am[i] * ca - s["bmax"][i] * cb for i in range(n))),
                "hi": array("d", (am[i] * ca - s["bmin"][i] * cb for i in range(n))),
                "a": array("d", (am[i] * self.lsb for i in range(n)))}

    def samples(self, k=K_NOMINAL, t0=0.0, seconds=0.25):
        """X of every sample in a short window (for the noise figure). The mean of channel A over each block
        stands for the reference, as the firmware's default filter does. Keep the window short."""
        s = self._scan()
        ca, cb = (1.0 - 1.0 / k) * self.lsb, self.lsb / k
        i0 = self.start_index + int(t0 * self.fs)
        i1 = i0 + int(seconds * self.fs)
        out = array("d")
        handles = {}
        try:
            for j in range(len(s["f_first"])):
                first, n = s["f_first"][j], s["f_n"][j]
                if first + n <= i0:
                    continue
                if first >= i1:
                    break
                fi = s["f_file"][j]
                if fi not in handles:
                    handles[fi] = open(self.files[fi][0], "rb")
                fh = handles[fi]
                fh.seek(s["f_blk"][j] * rr.BLOCK)
                b = fh.read(rr.BLOCK)
                mv = memoryview(b)[32:32 + 4 * n].cast("h")
                abar = sum(mv[0::2]) / float(n)
                lo, hi = max(0, i0 - first), min(n, i1 - first)
                out.extend(abar * ca - v * cb for v in mv[1::2][lo:hi])
        finally:
            for fh in handles.values():
                fh.close()
        return out


def mean_std(v):
    n = len(v)
    if n == 0:
        return float("nan"), float("nan")
    m = math.fsum(v) / n
    if n < 2:
        return m, 0.0
    return m, math.sqrt(math.fsum((x - m) ** 2 for x in v) / (n - 1))


def window_mean(bk, t0, t1):
    """Mean and standard deviation of the bucket means between t0 and t1 (s)."""
    t, x = bk["t"], bk["mean"]
    lo, hi = _bisect(t, t0), _bisect(t, t1)
    m, s = mean_std(x[lo:hi])
    return m, s, hi - lo


def _bisect(t, v):
    lo, hi = 0, len(t)
    while lo < hi:
        mid = (lo + hi) // 2
        if t[mid] < v:
            lo = mid + 1
        else:
            hi = mid
    return lo


def plateaus(bk, min_seconds=1.0, tol_abs=0.0015, tol_rel=0.03, settle=0.25):
    """Steady stretches of a staircase recording: the generator is stepped, each level held a few seconds.
    A stretch is steady while 50 ms means stay within tol_abs + tol_rel * level of its running mean.
    Returns a list of dicts t0, t1, mean, std, n (the first `settle` seconds of each stretch are left out)."""
    t, x = bk["t"], bk["mean"]
    if len(t) < 2:
        return []
    dt = (t[-1] - t[0]) / (len(t) - 1)
    grp = max(1, int(round(0.05 / dt)))
    gt, gx = [], []
    for i in range(0, len(t) - grp + 1, grp):
        gt.append(t[i + grp // 2])
        gx.append(math.fsum(x[i:i + grp]) / grp)
    out, start, acc = [], 0, []

    def close(end):
        if not acc:
            return
        t0, t1 = gt[start] + settle, gt[end - 1]
        if t1 - t0 >= min_seconds:
            m, s, n = window_mean(bk, t0, t1)
            out.append({"t0": t0, "t1": t1, "mean": m, "std": s, "n": n})

    for i, v in enumerate(gx):
        if acc:
            ref = math.fsum(acc) / len(acc)
            if abs(v - ref) > tol_abs + tol_rel * abs(ref):
                close(i)
                start, acc = i, []
        acc.append(v)
        if len(acc) > 40:                                           # running reference: the last 2 s
            acc.pop(0)
    close(len(gx))
    return out


def decimate(bk, max_points=1500):
    """Fewer points for a chart: per group the mean, the lowest and the highest value."""
    n = len(bk["t"])
    g = max(1, int(math.ceil(n / float(max_points))))
    t, m, lo, hi = [], [], [], []
    for i in range(0, n, g):
        j = min(n, i + g)
        t.append(bk["t"][(i + j - 1) // 2])
        m.append(math.fsum(bk["mean"][i:j]) / (j - i))
        lo.append(min(bk["lo"][i:j]))
        hi.append(max(bk["hi"][i:j]))
    return t, m, lo, hi


def to_volts(x, slope, intercept, g=1.0):
    """Volts peak at the J702A plane from X with the board's straight line X = slope * V + intercept."""
    return (x - intercept) / (slope * g)


def find_sessions(card_root):
    """Recording folders under <card>/RFVD/REC, oldest first (the folder name is the start time)."""
    rec = os.path.join(card_root, "RFVD", "REC")
    if not os.path.isdir(rec):
        rec = card_root
    out = []
    try:
        names = sorted(os.listdir(rec))
    except OSError:
        return out
    for n in names:
        d = os.path.join(rec, n)
        try:                                                   # a drive can hold folders that may not be opened
            if os.path.isdir(d) and any(f.upper().endswith(".RFV") for f in os.listdir(d)):
                out.append(d)
        except OSError:
            continue
    return out
