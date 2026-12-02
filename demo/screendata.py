"""Values for the emulated screen, from a recording and from the live link. A value that the source
does not have stays out (the screen shows '--'). Live values win over recording values."""
import os

SELFTEST_RESULT = {0: "SKIP", 1: "PASS", 2: "WARN", 3: "FAIL"}     # rfvd_selftest_t result codes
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
    log = state.get("log") or ""
    if log:
        for _ms, msg in reversed(rb.log_lines(log)):          # the carrier of the newest start, if any
            if msg.startswith("record start: ") or msg.startswith("ui: start "):
                for i, name in enumerate(CARRIER_SHORT):
                    if name in msg:
                        d["carrier_index"] = i
                        break
                break
        rows = rb.parse_selftest(log)
        if rows:
            d["selftest_rows"] = [(SELFTEST_RESULT.get(res, "?"), "%s: %s" % (name.lower(), det)) for name, (res, det) in rows.items()]
        if screen_state is not None:
            now_ms = a["uptime_s"] * 1000.0 if a else None
            st = screen_state(log, kit, now_ms=now_ms)
            if st:
                d["board_state"] = st
    return d


def merged(rec, state, kit, screen_state=None, past=None):
    """past: the recordings found on this PC (the board's own list on its card cannot be read through the ST-LINK)."""
    d = from_recording(rec)
    live = from_live(state, kit, screen_state=screen_state)
    if live:
        d.update(live)
    if past:
        d["past"] = [(r["name"], "%.0f MB, %d seg" % (r["bytes"] / 1e6, r["segments"])) for r in past]
        d["past_note"] = "on this PC"
    return d
