"""The status and request block g_bench_req of the measurement firmware rfvd-rev6-0.1.1-c1 (round-4 candidate).

Layout and protocol: src/bringup/bench_req.c of that build (C:\\RFVD\\Board1_flashed_firmware_2026-11-30\\source).
 - Every field is a 32-bit little-endian word; text fields are byte arrays.
 - magic 0x31515242 ("BRQ1"), version 1, size 0x4E0. After a reset the block reads magic 0 for about 1 s.
 - The firmware refreshes the status every 50 ms. `seq` is odd while it writes, even when the block is consistent.
 - The PC may write `request` (1 self-test, 2 record start, 3 record stop, 4 refresh) only while request == 0 and
   busy == 0. The firmware then does what the same button does, and fills last_request, last_rc, requests_done.
"""
import json
import re
import os
import struct
import time

MAGIC = 0x31515242
VERSION = 1
SIZE = 0x4E0
SEQ_OFF = 0x028
REQUEST_OFF = 0x00C

REQ_SELFTEST, REQ_REC_START, REQ_REC_STOP, REQ_REFRESH = 1, 2, 3, 4
REQ_TEXT = {1: "self-test", 2: "record start", 3: "record stop", 4: "refresh"}
# How long a request can block the firmware (bench_req.c), plus the ST-LINK reads.
REQ_TIMEOUT_S = {1: 45.0, 2: 25.0, 3: 45.0, 4: 10.0}

_HEAD = "<10I"            # 0x000 .. 0x024: magic .. last_msg (last_rc is signed, fixed below)
_STATUS = "<26I48s"       # 0x028 .. 0x0BF: seq .. scanner_mode, session_dir
_ST = "<8I"               # 0x0C0 .. 0x0DF
_ROW = "<12sI48s"         # 64 bytes, 16 rows from 0x0E0
assert struct.calcsize(_HEAD) == 0x28 and struct.calcsize(_STATUS) == 0x98 and struct.calcsize(_ST) == 0x20
assert struct.calcsize(_ROW) == 64 and 0xE0 + 16 * 64 == SIZE

HEAD_NAMES = ["magic", "version", "size", "request", "last_request", "last_rc", "requests_done", "busy", "last_ms", "last_msg"]
STATUS_NAMES = ["seq", "uptime_ms", "app_state", "carrier", "app_last_error", "rec_state", "record_seconds", "marks",
                "bytes_lo", "bytes_hi", "samples_lo", "samples_hi", "blocks_to_card", "halves_in", "halves_dropped",
                "samples_lost", "mcu_dropped", "gaps", "psram_backlog", "psram_high_water", "rec_last_error", "segment",
                "sd_state", "power_mode", "sd_group_blocks", "scanner_mode"]
ST_NAMES = ["st_runs", "st_rc", "st_ms", "st_count", "st_pass", "st_warn", "st_fail", "st_not_run"]
SIGNED = {"last_rc", "app_last_error", "rec_last_error", "st_rc"}

APP_STATE = {0: "idle", 1: "recording", 2: "calibrating", 3: "self-test", 4: "fault"}
REC_STATE = {0: "idle", 1: "starting", 2: "running", 3: "stopping", 4: "error"}
SD_STATE = {0: "no card", 1: "card present", 2: "mounted", 3: "error", 4: "safe to remove"}
POWER_MODE = {0: "start-up (linear regulator)", 1: "RECORD (linear regulator, display off)", 2: "SCREEN (switching regulator)",
              3: "changing", 4: "low battery", 5: "shutdown"}
CARRIER = {0: "1.5 T scanner, 63.866 MHz", 1: "MITS 64 MHz", 2: "3 T scanner, 127.732 MHz", 3: "MITS 128 MHz",
           4: "2.89 T scanner, 123.2 MHz"}
MSG = {0: "", 1: "no SD card", 2: "busy (calibration or self-test)", 3: "low battery", 4: "start failed",
       5: "hold RECORD to start", 6: "run ended while the display was off"}
# uil_err_text() of the same build: what the board's STATUS line would show
ERR = {0: "OK", -1: "Error", -2: "Timeout", -3: "Busy, try again", -4: "Bad setting", -5: "No SD card / no device",
       -6: "Data check failed", -7: "SD card full", -8: "SD or bus error", -9: "Not allowed now", -10: "Out of range",
       -11: "No calibration", -12: "No ADC data", -13: "ADC stream fault"}
RESULT = {0: "not run", 1: "PASS", 2: "WARN", 3: "FAIL"}

_HERE = os.path.dirname(os.path.abspath(__file__))


class BenchError(Exception):
    pass


def load_images():
    """The app-side list of firmware images that carry g_bench_req (demo/fw_images.json)."""
    with open(os.path.join(_HERE, "fw_images.json")) as f:
        return json.load(f)["images"]


def addresses(images):
    """Distinct (address, size) pairs of g_bench_req over the known images, with the image keys that use each."""
    out = {}
    for key, im in images.items():
        a, n = im["vars"]["g_bench_req"]
        out.setdefault((int(a, 16), int(n, 16)), []).append(key)
    return out


def _cstr(b):
    return b.split(b"\0", 1)[0].decode("ascii", "replace")


def decode(raw):
    """Field dict of one read of the whole block (SIZE bytes)."""
    if len(raw) < SIZE:
        raise BenchError("short read: %d of %d bytes" % (len(raw), SIZE))
    d = dict(zip(HEAD_NAMES, struct.unpack_from(_HEAD, raw, 0)))
    vals = struct.unpack_from(_STATUS, raw, 0x028)
    d.update(zip(STATUS_NAMES, vals[:26]))
    d["session_dir"] = _cstr(vals[26])
    d.update(zip(ST_NAMES, struct.unpack_from(_ST, raw, 0x0C0)))
    for k in SIGNED:
        if d[k] >= 0x80000000:
            d[k] -= 0x100000000
    d["bytes"] = d["bytes_lo"] | (d["bytes_hi"] << 32)
    d["samples"] = d["samples_lo"] | (d["samples_hi"] << 32)
    rows = []
    for i in range(min(d["st_count"], 16)):
        name, res, det = struct.unpack_from(_ROW, raw, 0x0E0 + 64 * i)
        rows.append((_cstr(name), res, _cstr(det)))
    d["rows"] = rows
    return d


def check(d):
    """None if the block is the expected one and ready; else the reason."""
    if d["magic"] == 0 and d["version"] == 0:
        return "starting (the block reads 0 for about 1 s after a reset)"
    if d["magic"] != MAGIC:
        return "magic 0x%08X, not 0x%08X" % (d["magic"], MAGIC)
    if d["version"] != VERSION or d["size"] != SIZE:
        return "version %d / size 0x%X, not %d / 0x%X" % (d["version"], d["size"], VERSION, SIZE)
    return None


def read(link, addr, strict=False, tries=3):
    """One read of the block, kept when seq is even (the firmware did not write it at that moment).
    The block goes over the wire in about 10 ms and the firmware rewrites it every 50 ms in a few microseconds,
    so a kept read mixes at most two refreshes 50 ms apart. strict=True follows bench_req.c exactly: seq is read
    once more after the block and must be equal (one more programmer call, about 1 s)."""
    last = None
    for _ in range(tries):
        d = decode(link.read(addr, SIZE))
        bad = check(d)
        if bad:
            raise BenchError(bad)
        if not d["seq"] & 1:
            if not strict:
                return d
            seq2 = struct.unpack("<I", link.read(addr + SEQ_OFF, 4))[0]
            if seq2 == d["seq"]:
                return d
        last = d
    last["torn"] = True              # the firmware rewrote the status during every read: values may be mixed
    return last


def request(link, addr, number, progress=None, poll_s=1.0, timeout_s=None):
    """Write one request number and wait until the firmware reports it done. Returns the block after the request.
    Checks before the write: the block is the expected one, the firmware is idle (request 0, busy 0)."""
    if number not in REQ_TEXT:
        raise BenchError("unknown request %r" % number)
    timeout_s = timeout_s or REQ_TIMEOUT_S[number]
    before = read(link, addr)
    if before["request"] != 0 or before["busy"] != 0:
        raise BenchError("the board is still busy with request %d" % (before["request"] or before["busy"]))
    link.write32(addr + REQUEST_OFF, number)
    t0 = time.time()
    while True:
        if link.kind != "sim":
            time.sleep(poll_s)
        try:
            d = read(link, addr)
        except BenchError as e:
            if "starting" in str(e):
                raise BenchError("the board restarted while it worked on the %s request" % REQ_TEXT[number])
            raise
        if d["uptime_ms"] + 2000 < before["uptime_ms"] or d["requests_done"] < before["requests_done"]:
            raise BenchError("the board restarted while it worked on the %s request" % REQ_TEXT[number])
        if d["requests_done"] >= before["requests_done"] + 1 and d["busy"] == 0 and d["request"] == 0:
            if d["last_request"] != number:
                raise BenchError("the board reports request %d as its last one, not %d" % (d["last_request"], number))
            return d
        if progress:
            progress(time.time() - t0, d)
        if time.time() - t0 > timeout_s:
            raise BenchError("the %s request was not finished after %d s (request %d, busy %d)"
                             % (REQ_TEXT[number], timeout_s, d["request"], d["busy"]))


def rc_text(rc):
    return "%s (%d)" % (ERR.get(rc, "Error"), rc) if rc else "OK"


def screen_state(d):
    """RECORDING / SCANNER MODE / None for the emulated screen, from the live block."""
    if d is None:
        return None
    if d["rec_state"] in (1, 2) or d["app_state"] == 1:
        return "RECORDING"
    if d["scanner_mode"]:
        return "SCANNER MODE"
    return None


def selftest_words(d):
    """(name, word, detail, result) of the self-test rows of the block (filled by request 1 since the last reset)."""
    return [(n, {0: "SKIP", 1: "PASS", 2: "WARN", 3: "FAIL"}.get(r, "?"), det, r) for n, r, det in (d or {}).get("rows", [])]


def fmt_bytes(n):
    """As uil_fmt_bytes(): decimal GB with one decimal from 1 GB, else MB."""
    return "%.1f GB" % (n // 100000000 / 10.0) if n >= 1000000000 else "%d MB" % (n // 1000000)


def fmt_uptime(ms):
    s = ms // 1000
    return "%d h %02d min %02d s" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else "%d min %02d s" % (s // 60, s % 60)


# ---------------------------------------------------------------- temperatures from the self-test
# The measurement firmware gives temperatures to the PC only in its self-test row TEMPS (temps_selftest()):
#   "TMP117 24.12C SHT40 23.5C 45%RH"   or, with the SHT40 failed, "TMP117 24.12C, SHT40 fail -5"
_T_BOTH = re.compile(r"TMP117 (-?\d+(?:\.\d+)?)C SHT40 (-?\d+(?:\.\d+)?)C (\d+)%RH")
_T_BOARD = re.compile(r"TMP117 (-?\d+(?:\.\d+)?)C")


def temps_from_detail(detail):
    """(board °C, air °C or None, RH % or None) from a TEMPS row detail, or None."""
    m = _T_BOTH.search(detail or "")
    if m:
        return float(m.group(1)), float(m.group(2)), float(m.group(3))
    m = _T_BOARD.search(detail or "")
    return (float(m.group(1)), None, None) if m else None


def normalise_log(text):
    """The PC's self-test logs its rows as 'swd selftest <name>: ...', the buttons' one as 'selftest <name>: ...'.
    The kit's parser knows the second form only."""
    return (text or "").replace("] swd selftest ", "] selftest ")


def selftest_temps(log_text, log_lines):
    """[(board ms, board °C, air °C or None, RH or None)] of every TEMPS row in the log (both self-test paths)."""
    out = []
    for ms, msg in log_lines(normalise_log(log_text)):
        if msg.startswith("selftest TEMPS: "):
            t = temps_from_detail(msg)
            if t:
                out.append((ms,) + t)
    return out


# ---------------------------------------------------------------- live temperatures (s_t of temp_sensors.c)
_TEMPS_LOG = re.compile(r"temps: TMP117 id 0x([0-9A-Fa-f]{4}), SHT40 serial ([0-9A-Fa-f]{8})")


def window_reader(link, spec):
    """get(address, size) over one read of the image's statics window (fw_images.json 'window')."""
    base, size = int(spec[0], 16), int(spec[1], 16)
    raw = link.read(base, size)

    def get(addr, n):
        o = addr - base
        if o < 0 or o + n > len(raw):
            raise BenchError("0x%08X is outside the statics window" % addr)
        return raw[o:o + n]
    return get


def decode_temps(get, spec):
    """The temperature statics of temp_sensors.c (spec: the 'temps' entry of fw_images.json)."""
    a = lambda name: int(spec[name], 16)
    st = get(a("s_t"), 24)
    t = dict(zip(("tmp117_c", "sht40_c", "sht40_rh", "mcu_die_c"), struct.unpack_from("<4f", st, 0)))
    t["tmp117_ok"], t["sht40_ok"] = st[16], st[17]
    t["rtc"] = struct.unpack_from("<I", st, 20)[0]
    t["tmp_id"] = struct.unpack("<H", get(a("s_tmp_id"), 2))[0]
    t["sht_serial"] = struct.unpack("<I", get(a("s_sht_serial"), 4))[0]
    t["tmp_present"], t["sht_present"] = get(a("s_tmp_present"), 1)[0], get(a("s_sht_present"), 1)[0]
    return t


def read_temps(link, spec):
    """The temperature statics in their own read (the window read covers them too)."""
    return decode_temps(window_reader(link, spec["read"]), spec)


def temps_check(t, log_text=None):
    """None when the values can only come from the firmware's temperature statics; else the reason.
    A wrong address must not pass: one sensor identity must be confirmed (TMP117 ID 0x0117 read by the
    firmware, or the ID and SHT40 serial of the firmware's own 'temps:' log line)."""
    import math
    if any(t[k] not in (0, 1) for k in ("tmp117_ok", "sht40_ok", "tmp_present", "sht_present")):
        return "flag bytes are not 0 or 1"
    confirmed = []
    if t["tmp_present"] and (t["tmp_id"] & 0x0FFF) == 0x0117:
        confirmed.append("TMP117 ID 0x%04X" % t["tmp_id"])
    m = None
    for m in _TEMPS_LOG.finditer(log_text or ""):
        pass
    if m is not None:
        if (int(m.group(1), 16), int(m.group(2), 16)) != (t["tmp_id"], t["sht_serial"]):
            return "sensor ID / serial differ from the firmware log (%s / %s)" % (m.group(1), m.group(2))
        confirmed.append("log ID/serial")
    if not confirmed:
        return "no sensor identity confirms the address (TMP117 ID reads 0x%04X)" % t["tmp_id"]
    if t["tmp117_ok"] and not (math.isfinite(t["tmp117_c"]) and -20.0 < t["tmp117_c"] < 85.0):
        return "board temperature %r out of range" % t["tmp117_c"]
    if t["sht40_ok"] and not (math.isfinite(t["sht40_c"]) and -20.0 < t["sht40_c"] < 85.0 and 0.0 <= t["sht40_rh"] <= 100.0):
        return "air values %r / %r out of range" % (t["sht40_c"], t["sht40_rh"])
    if not (math.isfinite(t["mcu_die_c"]) and -45.0 < t["mcu_die_c"] < 130.0):
        return "processor temperature %r out of range" % t["mcu_die_c"]
    t["confirmed_by"] = ", ".join(confirmed)
    return None


# ---------------------------------------------------------------- live battery (s_status of battery.c)
BATT_TEMP_UNKNOWN = -32768                     # INT16_MIN: no pack temperature
# BQ25798 FAULT_Status_0 (REG20) and FAULT_Status_1 (REG21); bits 31:16 hold the same flags latched (REG26/REG27)
FAULT_BITS = {0: "VAC1 over-voltage", 1: "VAC2 over-voltage", 2: "converter over-current", 3: "battery over-current",
              4: "input over-current", 5: "battery over-voltage", 6: "VBUS over-voltage", 7: "battery current regulation",
              8 + 2: "thermal shutdown", 8 + 4: "OTG under-voltage", 8 + 5: "OTG over-voltage", 8 + 6: "VSYS over-voltage",
              8 + 7: "VSYS short"}


def decode_battery(get, spec):
    """rfvd_battery_status_t s_status (24 bytes) and the cut-off flags of battery.c."""
    a = lambda name: int(spec[name], 16)
    raw = get(a("s_status"), 24)
    b = dict(zip(("vbat_mv", "vsys_mv", "vbus_mv"), struct.unpack_from("<3H", raw, 0)))
    b.update(zip(("ibat_ma", "pack_temp_centi_c", "charger_die_centi_c"), struct.unpack_from("<3h", raw, 6)))
    b["soc_pct"] = raw[12]
    for i, k in enumerate(("vbus_present", "charging", "charge_done", "low_battery", "critical")):
        b[k] = raw[13 + i]
    b["pad"] = raw[18:20]
    b["faults"] = struct.unpack_from("<I", raw, 20)[0]
    cut = get(a("s_cut"), 5)
    b["cut_low"], b["cut_critical"] = cut[3], cut[4]
    b["fail_count"] = get(a("s_fail"), 1)[0]
    b["all_zero"] = not any(raw)
    return b


def battery_check(b):
    """None when the values can only be the firmware's battery status; else the reason."""
    if b["all_zero"]:
        return "the battery block reads all zero (the firmware sets the charge to 255 = unknown at start-up)"
    flags = ("vbus_present", "charging", "charge_done", "low_battery", "critical", "cut_low", "cut_critical")
    if any(b[k] not in (0, 1) for k in flags):
        return "flag bytes are not 0 or 1"
    if b["pad"] != b"\0\0":
        return "padding bytes are not 0"
    if b["soc_pct"] > 100 and b["soc_pct"] != 255:
        return "charge %d %%" % b["soc_pct"]
    if b["vbat_mv"] > 20000 or b["vsys_mv"] > 20000 or b["vbus_mv"] > 30000:
        return "voltages out of range"
    if (b["low_battery"], b["critical"]) != (b["cut_low"], b["cut_critical"]) and b["fail_count"] < 5:
        return "low / critical differ from the cut-off state"
    return None


def fault_text(raw):
    names = [n for bit, n in FAULT_BITS.items() if raw >> bit & 1]
    latched = [n for bit, n in FAULT_BITS.items() if raw >> (16 + bit) & 1 and n not in names]
    if not names and not latched:
        return "none"
    return ", ".join(names + ["%s (earlier)" % n for n in latched])


def power_tag(b):
    """The tag of the board's STATUS screen (ui.c fields_status)."""
    return ("CRITICAL" if b["critical"] else "LOW!" if b["low_battery"] else "FULL" if b["charge_done"]
            else "CHARGING" if b["charging"] else "ON USB" if b["vbus_present"] else "ON BATT")
