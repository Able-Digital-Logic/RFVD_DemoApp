"""Values for the emulated screen, from a recording and from the live link. A value that the source
does not have stays out (the screen shows '--'). Live values win over recording values."""
import os

from . import bench_req as br

SELFTEST_RESULT = {0: "SKIP", 1: "PASS", 2: "WARN", 3: "FAIL"}     # rfvd_selftest_t result codes
NOW_KEYS = ("battery_pct", "battery_v", "power_tag", "board_c", "mcu_c", "air_c", "rh", "pack_c", "v5a_v", "sd_mounted", "sd_text")
CARRIER_SHORT = ["1.5 T 63.87 MHz", "MITS 64.00 MHz", "3 T 127.73 MHz", "MITS 128.00 MHz", "2.89 T 123.2 MHz"]


def hms(s):
    s = int(s)
    return "%d:%02d:%02d" % (s // 3600, (s // 60) % 60, s % 60)


def from_recording(rec):
    if rec is None or not rec.loaded:
        return {}
    m, chk = rec.meta, rec.check
    c = int(m.get("carrier", 0))
    d = {"source": "recording %s" % rec.name, "fw": m.get("fw_version"), "uid": m.get("board_uid"), "carrier_index": c,
         "carrier": rec.carrier_text, "carrier_short": CARRIER_SHORT[c] if 0 <= c < len(CARRIER_SHORT) else rec.carrier_text,
         "sd_mounted": True, "sd_text": "card used for this recording",
         "last_run": "%s, %d marks, %d gaps" % (hms(chk["seconds"]), chk.get("marks", 0), chk.get("gaps", 0)),
         "record_cal": "Cal: not stored in the recording"}
    if rec.hk:
        h = rec.hk[-1]
        d.update(battery_pct=h.get("soc_pct"), battery_v=h.get("vbat_mv", 0) / 1000.0, power_tag="ON BATT",
                 board_c=h.get("tmp117_c"), mcu_c=h.get("mcu_c"), air_c=h.get("sht40_c"), rh=h.get("rh"),
                 v5a_v=h.get("v5a_mv", 0) / 1000.0)
    d["past"] = [(rec.name, "%.0f MB, %d seg" % (rec.size_bytes / 1e6, len(rec.segments)))]
    return d


def from_live(state, kit, screen_events=None, screen_state=None):
    if not state or not state.get("connected"):
        return {}
    rb = kit.rb
    image = state.get("image")
    d = {"source": "live board (%s firmware)" % image}
    snap = state.get("snap") or {}
    a, b = snap.get("g_bringup_3a"), snap.get("g_bringup_3b")
    if image in ("bench", "storage") and a and b:
        d.update(uid="%08X%08X%08X" % (a["uid0"], a["uid1"], a["uid2"]), dev=a["dev_rev"] & 0xFFF, rev=(a["dev_rev"] >> 16) & 0xFFFF,
                 sysclk_mhz=a["sysclk_hz"] / 1e6, hclk_mhz=a["hclk_hz"] / 1e6,
                 lse="running" if a["lse_ready"] else "NOT running", reset_cause=rb.RESET_TEXT.get(a["reset_cause"], str(a["reset_cause"])),
                 uptime=hms(a["uptime_s"]), supply_mode=rb.MODE_TEXT.get(b["mode"], str(b["mode"])),
                 charging="forbidden" if not b["charge_allowed"] else "ALLOWED", v5a_v=b["v5a_mv"] / 1000.0,
                 fw=kit.manifest["images"][image]["file"] + " (kit)")
        if b.get("charger_read_rc", -1) == 0 and b.get("vbat_mv"):
            d.update(battery_v=b["vbat_mv"] / 1000.0, power_tag="ON BATT")
        if b.get("tmp117_ok"):
            d["board_c"] = b["tmp117_centi_c"] / 100.0
        if b["mode"] in (0, 1) and not b["buck_sync_pin"]:
            d["bench_line"] = "Bench display: LDO, buck off"
        if image == "storage":
            d["sd_text"] = "storage test firmware: no screen"
    bench = state.get("bench") if image == "bench_req" else None
    now_ms = a["uptime_s"] * 1000.0 if a else None
    if bench:
        d["source"] = "live board (measurement firmware, status block)"
        d.update(fw=state.get("bench_label"), uptime=hms(bench["uptime_ms"] // 1000),
                 supply_mode=br.POWER_MODE.get(bench["power_mode"], "?"), sd_mounted=bench["sd_state"] == 2,
                 sd_text=br.SD_STATE.get(bench["sd_state"], "?"))
        now_ms = bench["uptime_ms"]
        if 0 <= bench["carrier"] < len(CARRIER_SHORT):
            d["carrier_index"] = bench["carrier"]
        if bench["power_mode"] in (0, 1):
            d["bench_line"] = "Bench display: LDO, buck off"
        if bench["record_seconds"] or bench["bytes"]:
            d["last_run"] = "%s, %s, %d marks, %d gaps" % (hms(bench["record_seconds"]), br.fmt_bytes(bench["bytes"]),
                                                            bench["marks"], bench["gaps"])
        if bench["rows"]:
            d["selftest_rows"] = [(w, "%s: %s" % (n.lower(), det)) for n, w, det, _r in br.selftest_words(bench)]
            t = next((br.temps_from_detail(det) for n, _r, det in bench["rows"] if n == "TEMPS"), None)
            if t and not state.get("live_temps"):
                d["board_c"] = t[0]
                if t[1] is not None:
                    d.update(air_c=t[1], rh=t[2])
        bt = state.get("live_battery")
        if bt:
            d.update(battery_v=bt["vbat_mv"] / 1000.0, power_tag=br.power_tag(bt))
            if bt["soc_pct"] <= 100:
                d["battery_pct"] = bt["soc_pct"]
            if bt["pack_temp_centi_c"] != br.BATT_TEMP_UNKNOWN:
                d["pack_c"] = bt["pack_temp_centi_c"] / 100.0
        if bench["app_last_error"]:
            d["last_error"] = "%d: %s" % (bench["app_last_error"], br.ERR.get(bench["app_last_error"], "Error"))
        lt = state.get("live_temps")
        if lt:
            d["mcu_c"] = lt["mcu_die_c"]
            if lt["tmp117_ok"]:
                d["board_c"] = lt["tmp117_c"]
            if lt["sht40_ok"]:
                d.update(air_c=lt["sht40_c"], rh=lt["sht40_rh"])
        live_st = br.screen_state(bench)
        if live_st == "RECORDING":
            d["board_state"] = "RECORDING: %s, %s" % (hms(bench["record_seconds"]), br.fmt_bytes(bench["bytes"]))
            d["board_state_src"] = "from the board's status block"
        elif live_st:
            d["board_state"] = live_st
            d["board_state_src"] = "from the board's status block"
    diag = state.get("diagnosis") or {}
    if image == "not in the kit" and diag.get("version"):
        d["fw"] = diag["version"] + " (not in the kit)"
    log = br.normalise_log(state.get("log") or "")
    if log and not bench:
        for _ms, msg in reversed(rb.log_lines(log)):          # the carrier of the newest start, if any
            if msg.startswith("record start: ") or msg.startswith("ui: start "):
                for i, name in enumerate(CARRIER_SHORT):
                    if name in msg:
                        d["carrier_index"] = i
                        break
                break
    if log:
        rows = rb.parse_selftest(log)
        if rows and "selftest_rows" not in d:
            d["selftest_rows"] = [(SELFTEST_RESULT.get(res, "?"), "%s: %s" % (name.lower(), det)) for name, (res, det) in rows.items()]
        if screen_state is not None and "board_state" not in d:
            st = screen_state(log, kit, now_ms=now_ms)
            if st == "RECORDING" and bench:
                st = "RUN ENDED"                              # the status block says it is not recording
            if st:
                d["board_state"] = st
    return d


def merged(rec, state, kit, screen_state=None, past=None):
    """past: the recordings found on this PC (the board's own list on its card cannot be read through the ST-LINK)."""
    d = from_recording(rec)
    live = from_live(state, kit, screen_state=screen_state)
    if live:
        for k in NOW_KEYS:                    # the board's present state: only from the live board, not from an old recording
            d.pop(k, None)
        d.update(live)
    if past:
        d["past"] = [(r["name"], "%.0f MB, %d seg" % (r["bytes"] / 1e6, r["segments"])) for r in past]
        d["past_note"] = "on this PC"
    return d
