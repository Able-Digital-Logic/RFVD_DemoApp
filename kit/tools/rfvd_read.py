#!/usr/bin/env python3
"""rfvd_read.py - read RFVD Rev6 record sessions from the microSD card.

Owner: STO-1. Format: docs/RECORD_FORMAT.md (RFVD_BLOCK_VERSION 1).

Every block is checked (magic, version, type, item count, CRC-32) and the seq chain is followed
inside each segment. A segment stops at the first invalid block or seq break; if the card still
holds /RFVD/OPEN_REC.JNL for the session (the recorder has not recovered it yet), the segment is
read only up to the committed block count, because the pre-allocated tail may hold blocks of an
older, deleted recording.

Usage:
  rfvd_read.py info   <session-dir | SEGnnnn.RFV ...>
  rfvd_read.py verify <session-dir | SEGnnnn.RFV ...>          exit code 1 on any bad block
  rfvd_read.py csv    <session-dir | ...> -o OUTDIR             ext.csv, mcu.csv, events.csv, hk.csv
  rfvd_read.py npz    <session-dir | ...> -o FILE.npz           NumPy arrays (needs numpy)
  Options: --journal PATH (default: <card>/RFVD/OPEN_REC.JNL next to the session), --volts

Python 3.8+, standard library only (numpy only for npz).
"""
import argparse
import csv
import os
import struct
import sys
import zlib

BLOCK = 16384
HDR = struct.Struct("<IHHIIQII")            # magic, version, type, seq, n_items, first_index, flags, crc32
MAGIC = 0x42564652
VERSION = 1
BLK_META, BLK_EXT, BLK_MCU, BLK_EVT, BLK_HK = 1, 2, 3, 4, 5
TYPE_NAMES = {1: "META", 2: "EXT_SAMPLES", 3: "MCU_DECIM", 4: "EVENTS", 5: "HOUSEKEEPING"}
ITEM = {BLK_META: 152, BLK_EXT: 4, BLK_MCU: 4, BLK_EVT: 24, BLK_HK: 24}
PAYLOAD = BLOCK - HDR.size
META = struct.Struct("<I3I24sIIHHIIQffffI64s")   # 152 bytes, packed
EVT = struct.Struct("<QIHhi4x")                  # 24 bytes, natural alignment
HK = struct.Struct("<IhhHhHHhHBBH")             # 24 bytes, packed
JNL = struct.Struct("<IHHII24sIIIIQI")          # 68 bytes
JNL_MAGIC = 0x4A564652
EVENT_NAMES = {0: "NONE", 1: "RECORD_START", 2: "RECORD_STOP", 3: "MARK", 4: "OVERLOAD_ON",
               5: "OVERLOAD_OFF", 6: "PULSE_START", 7: "PULSE_END", 8: "GAIN_CHECK",
               9: "TEMPERATURE", 10: "BATTERY", 11: "POWER_MODE", 12: "DATA_GAP", 13: "ERROR"}
CARRIERS = ["1.5 T 63.866 MHz", "MITS 64.000 MHz", "3 T 127.732 MHz", "MITS 128.000 MHz",
            "2.89 T 123.2 MHz"]

assert HDR.size == 32 and META.size == 152 and EVT.size == 24 and HK.size == 24 and JNL.size == 68


def block_crc(b):
    """CRC-32/IEEE over the block with bytes 28..31 taken as zero (crc32_ieee in platform.h)."""
    c = zlib.crc32(b[:28])
    c = zlib.crc32(b"\0\0\0\0", c)
    return zlib.crc32(b[32:], c) & 0xFFFFFFFF


def check_block(b):
    """Returns (header tuple, None) for a valid block, or (header or None, reason)."""
    if len(b) != BLOCK:
        return None, "short block"
    h = HDR.unpack_from(b)
    magic, version, typ, seq, n, first, flags, crc = h
    if magic != MAGIC:
        return h, "bad magic"
    if version != VERSION:
        return h, "version %d" % version
    if typ not in ITEM:
        return h, "type %d" % typ
    cap = 1 if typ == BLK_META else PAYLOAD // ITEM[typ]
    if (typ == BLK_META and n != 1) or n > cap:
        return h, "n_items %d" % n
    if block_crc(b) != crc:
        return h, "CRC"
    return h, None


def expected_seq(meta_seq, index):
    return meta_seq if index == 0 else (meta_seq + index - 1) & 0xFFFFFFFF


def parse_meta(b):
    f = META.unpack_from(b, HDR.size)
    return {
        "meta_version": f[0], "board_uid": "%08X-%08X-%08X" % (f[1], f[2], f[3]),
        "fw_version": f[4].split(b"\0")[0].decode("ascii", "replace"),
        "fs_num": f[5], "fs_den": f[6], "carrier": f[7], "mcu_decimation": f[8],
        "cal_record_crc": f[9], "start_rtc_seconds": f[10], "start_index": f[11],
        "ad7380_lsb_volts": f[12], "mcu_lsb_volts": f[13], "board_temp_c_at_start": f[14],
        "session_gain_g": f[15], "segment_index": f[16],
        "operator_note": f[17].split(b"\0")[0].decode("ascii", "replace"),
    }


def read_journal(path):
    """Newest valid journal slot as a dict, or None."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(1024)
    except OSError:
        return None
    best = None
    for off in (0, 512):
        s = raw[off:off + JNL.size]
        if len(s) < JNL.size:
            continue
        f = JNL.unpack(s)
        if f[0] != JNL_MAGIC or f[1] != 1 or f[2] != JNL.size:
            continue
        if zlib.crc32(s[:64]) & 0xFFFFFFFF != f[11]:
            continue
        j = {"generation": f[3], "start_rtc": f[4], "session": f[5].split(b"\0")[0].decode("ascii", "replace"),
             "segment": f[6], "seg_blocks": f[7], "seg_cap_blocks": f[8], "meta_seq": f[9], "session_bytes": f[10]}
        if best is None or ((j["generation"] - best["generation"]) & 0xFFFFFFFF) < 0x80000000:
            best = j
    return best


def rtc_to_text(s):
    import datetime
    return (datetime.datetime(2000, 1, 1) + datetime.timedelta(seconds=s)).strftime("%Y-%m-%d %H:%M:%S")


class Segment:
    """One SEGnnnn.RFV: valid blocks in order, plus a report."""

    def __init__(self, path, limit_blocks=None):
        self.path = path
        self.blocks = []        # (index, header tuple, raw bytes)
        self.meta = None
        self.problems = []      # (index, reason)
        self.stopped_at = None
        size = os.path.getsize(path)
        self.n_file_blocks = size // BLOCK
        if size % BLOCK:
            self.problems.append((self.n_file_blocks, "file size not a multiple of 16384"))
        limit = self.n_file_blocks if limit_blocks is None else min(limit_blocks, self.n_file_blocks)
        with open(path, "rb") as fh:
            meta_seq = None
            for i in range(limit):
                b = fh.read(BLOCK)
                h, why = check_block(b)
                if why is None and i == 0 and h[2] != BLK_META:
                    why = "block 0 is not META"
                if why is None and i > 0 and h[2] == BLK_META:
                    why = "META inside the segment"
                if why is None and i > 0 and h[3] != expected_seq(meta_seq, i):
                    why = "seq %d, expected %d" % (h[3], expected_seq(meta_seq, i))
                if why is not None:
                    self.problems.append((i, why))
                    self.stopped_at = i
                    break
                if i == 0:
                    meta_seq = h[3]
                    self.meta = parse_meta(b)
                self.blocks.append((i, h, b))


def find_segments(paths):
    """Expands a session folder into its SEG files, in index order."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            names = sorted(n for n in os.listdir(p) if n.upper().startswith("SEG") and n.upper().endswith(".RFV"))
            out.extend(os.path.join(p, n) for n in names)
        else:
            out.append(p)
    return out


def default_journal(seg_path):
    # <card>/RFVD/REC/<session>/SEGnnnn.RFV -> <card>/RFVD/OPEN_REC.JNL
    sess_dir = os.path.dirname(os.path.abspath(seg_path))
    return os.path.join(os.path.dirname(os.path.dirname(sess_dir)), "OPEN_REC.JNL")


def load(paths, journal_path=None):
    segs = []
    for sp in find_segments(paths):
        jp = journal_path or default_journal(sp)
        j = read_journal(jp)
        limit = None
        sess = os.path.basename(os.path.dirname(os.path.abspath(sp)))
        if j is not None and j["session"] == sess:
            idx = int(os.path.basename(sp)[3:7])
            if idx == j["segment"]:
                limit = j["seg_blocks"]
            elif idx > j["segment"]:
                limit = 0
        segs.append(Segment(sp, limit))
    return segs


def cmd_info(segs, args):
    bad = 0
    for s in segs:
        print("%s: %d file blocks, %d valid" % (s.path, s.n_file_blocks, len(s.blocks)))
        if s.meta:
            m = s.meta
            fs = m["fs_num"] / m["fs_den"] if m["fs_den"] else 0.0
            carrier = CARRIERS[m["carrier"]] if m["carrier"] < len(CARRIERS) else str(m["carrier"])
            print("  board %s, fw %s, fs %.3f S/s, carrier %s, start %s, segment %d" %
                  (m["board_uid"], m["fw_version"], fs, carrier, rtc_to_text(m["start_rtc_seconds"]),
                   m["segment_index"]))
        counts = {}
        for _, h, _ in s.blocks:
            counts[h[2]] = counts.get(h[2], 0) + 1
        print("  " + ", ".join("%s %d" % (TYPE_NAMES[t], c) for t, c in sorted(counts.items())))
        for i, why in s.problems:
            print("  block %d: %s" % (i, why))
        if s.stopped_at is not None and s.stopped_at < s.n_file_blocks:
            print("  stopped at block %d of %d (rest ignored)" % (s.stopped_at, s.n_file_blocks))
        bad += sum(1 for _, why in s.problems if not why.startswith("bad magic"))
    return 1 if bad and args.cmd == "verify" else 0


def iter_items(segs, typ):
    for s in segs:
        for _, h, b in s.blocks:
            if h[2] == typ:
                yield s, h, b


def session_meta(segs):
    for s in segs:
        if s.meta:
            return s.meta
    return None


def cmd_csv(segs, args):
    os.makedirs(args.out, exist_ok=True)
    m = session_meta(segs) or {"ad7380_lsb_volts": 76.294e-6, "mcu_lsb_volts": 3.0 / 16384,
                               "mcu_decimation": 8, "fs_num": 100000000, "fs_den": 135}
    k_ext, k_mcu = m["ad7380_lsb_volts"], m["mcu_lsb_volts"]
    dec = m["mcu_decimation"] or 1
    with open(os.path.join(args.out, "ext.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["index", "a", "b", "flags"] + (["a_volts", "b_volts"] if args.volts else []))
        for _, h, b in iter_items(segs, BLK_EXT):
            for i, (a, bb) in enumerate(struct.iter_unpack("<hh", b[32:32 + 4 * h[4]])):
                row = [h[5] + i, a, bb, h[6]]
                if args.volts:
                    row += ["%.6e" % (a * k_ext), "%.6e" % (bb * k_ext)]
                w.writerow(row)
    with open(os.path.join(args.out, "mcu.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["index", "venv", "eref", "flags"] + (["venv_volts", "eref_volts"] if args.volts else []))
        for _, h, b in iter_items(segs, BLK_MCU):
            for i, (v, e) in enumerate(struct.iter_unpack("<HH", b[32:32 + 4 * h[4]])):
                row = [h[5] + i * dec, v, e, h[6]]
                if args.volts:
                    row += ["%.6e" % (v * k_mcu), "%.6e" % (e * k_mcu)]
                w.writerow(row)
    with open(os.path.join(args.out, "events.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["sample_index", "rtc_seconds", "time", "type", "name", "arg"])
        for _, h, b in iter_items(segs, BLK_EVT):
            for si, rtc, t, _, arg in EVT.iter_unpack(b[32:32 + EVT.size * h[4]]):
                w.writerow([si, rtc, rtc_to_text(rtc), t, EVENT_NAMES.get(t, "?"), arg])
    with open(os.path.join(args.out, "hk.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["rtc_seconds", "tmp117_c", "sht40_c", "sht40_rh", "mcu_die_c", "vbat_mv", "vsys_mv",
                    "ibat_ma", "v5a_mv", "soc_pct", "power_mode"])
        for _, h, b in iter_items(segs, BLK_HK):
            for f in HK.iter_unpack(b[32:32 + HK.size * h[4]]):
                w.writerow([f[0], f[1] / 100, f[2] / 100, f[3] / 100, f[4] / 100] + list(f[5:11]))
    print("wrote ext.csv, mcu.csv, events.csv, hk.csv to %s" % args.out)
    return 0


def cmd_npz(segs, args):
    import numpy as np
    m = session_meta(segs) or {}
    def cat(typ, dtype):
        parts = [np.frombuffer(b, dtype=dtype, count=h[4], offset=32) for _, h, b in iter_items(segs, typ)]
        return np.concatenate(parts) if parts else np.zeros(0, dtype=dtype)
    def idx(typ, step):
        parts = [h[5] + np.arange(h[4], dtype=np.uint64) * np.uint64(step) for _, h, _ in iter_items(segs, typ)]
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.uint64)
    ext = cat(BLK_EXT, np.dtype([("a", "<i2"), ("b", "<i2")]))
    mcu = cat(BLK_MCU, np.dtype([("venv", "<u2"), ("eref", "<u2")]))
    evt = cat(BLK_EVT, np.dtype([("sample_index", "<u8"), ("rtc_seconds", "<u4"), ("type", "<u2"),
                                 ("reserved", "<i2"), ("arg", "<i4"), ("pad", "<u4")]))
    hk = cat(BLK_HK, np.dtype([("rtc_seconds", "<u4"), ("tmp117_centi_c", "<i2"), ("sht40_centi_c", "<i2"),
                               ("sht40_centi_rh", "<u2"), ("mcu_die_centi_c", "<i2"), ("vbat_mv", "<u2"),
                               ("vsys_mv", "<u2"), ("ibat_ma", "<i2"), ("v5a_mv", "<u2"), ("soc_pct", "u1"),
                               ("power_mode", "u1"), ("reserved", "<u2")]))
    np.savez(args.out, ext_a=ext["a"], ext_b=ext["b"], ext_index=idx(BLK_EXT, 1),
             mcu_venv=mcu["venv"], mcu_eref=mcu["eref"], mcu_index=idx(BLK_MCU, m.get("mcu_decimation", 8) or 1),
             events=evt, housekeeping=hk,
             fs_num=m.get("fs_num", 0), fs_den=m.get("fs_den", 1),
             ad7380_lsb_volts=m.get("ad7380_lsb_volts", 0.0), mcu_lsb_volts=m.get("mcu_lsb_volts", 0.0))
    print("wrote %s (%d ext, %d mcu, %d events, %d hk)" % (args.out, len(ext), len(mcu), len(evt), len(hk)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read and verify RFVD record sessions.")
    ap.add_argument("cmd", choices=["info", "verify", "csv", "npz"])
    ap.add_argument("paths", nargs="+", help="session folder(s) or SEGnnnn.RFV file(s)")
    ap.add_argument("-o", "--out", help="output folder (csv) or file (npz)")
    ap.add_argument("--journal", help="OPEN_REC.JNL to honour (default: found next to the session)")
    ap.add_argument("--volts", action="store_true", help="csv: add columns in volts")
    args = ap.parse_args(argv)
    segs = load(args.paths, args.journal)
    if not segs:
        print("no segment files found", file=sys.stderr)
        return 2
    if args.cmd in ("info", "verify"):
        return cmd_info(segs, args)
    if not args.out:
        ap.error("-o is required for %s" % args.cmd)
    return cmd_csv(segs, args) if args.cmd == "csv" else cmd_npz(segs, args)


if __name__ == "__main__":
    sys.exit(main())
