"""Page 2: what the board reports about itself (E6 data) and its temperatures."""
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

from . import bench_req as br
from . import style
from .app import Page, figure
from .bench_controls import BenchControls

LIMIT_OFF_C, LIMIT_WAKE_C = 70.0, 65.0      # the firmware keeps the screen off above 70 °C until 65 °C


def live_rows(state, kit):
    """(item, value, judgement) rows from the bench or storage firmware's bring-up block."""
    rb = kit.rb
    snap = (state or {}).get("snap") or {}
    a, b = snap.get("g_bringup_3a"), snap.get("g_bringup_3b")
    if not a or not b:
        return []
    ok = lambda c: "PASS" if c else "CHECK"
    rows = [
        ("Firmware", kit.manifest["images"][state["image"]]["file"], ""),
        ("Board serial number (MCU UID)", "%08X%08X%08X" % (a["uid0"], a["uid1"], a["uid2"]), ""),
        ("Device ID / silicon revision", "0x%03X / 0x%04X" % (a["dev_rev"] & 0xFFF, (a["dev_rev"] >> 16) & 0xFFFF), ok((a["dev_rev"] & 0xFFF) == 0x450)),
        ("Processor clock (as set up)", "%.0f MHz" % (a["sysclk_hz"] / 1e6), ok(a["sysclk_hz"] == 200000000)),
        ("Bus clock (as set up)", "%.0f MHz" % (a["hclk_hz"] / 1e6), ok(a["hclk_hz"] == 100000000)),
        ("External crystal ready", "yes" if a["hse_ready"] else "no", ok(a["hse_ready"])),
        ("32 kHz crystal running", "yes" if a["lse_ready"] else "no", ok(a["lse_ready"])),
        ("Reset cause", rb.RESET_TEXT.get(a["reset_cause"], str(a["reset_cause"])), ""),
        ("Up time", "%d s" % a["uptime_s"], ""),
        ("Supply mode", rb.MODE_TEXT.get(b["mode"], str(b["mode"])), ok(b["mode"] in (0, 1))),
        ("Switching-regulator clock pin", "high" if b["buck_sync_pin"] else "low", ok(not b["buck_sync_pin"])),
        ("Charging allowed", "yes" if b["charge_allowed"] else "no (forbidden)", ok(not b["charge_allowed"])),
        ("Charger chip", "answers" if b["charger_read_rc"] == 0 else "no answer (%d)" % b["charger_read_rc"], ok(b["charger_read_rc"] == 0)),
        ("Pack voltage (charger chip)", "%.3f V" % (b["vbat_mv"] / 1000.0), ""),
        ("USB voltage seen by the charger", "%.2f V" % (b["vbus_mv"] / 1000.0), ok(b["vbus_mv"] < 1000)),
        ("+5V_A monitor", "%.3f V" % (b["v5a_mv"] / 1000.0), ""),
        ("Board temperature (TMP117)", ("%.2f °C" % (b["tmp117_centi_c"] / 100.0)) if b["tmp117_ok"] else "no answer", ok(b["tmp117_ok"])),
    ]
    rows += selftest_rows(state, kit)
    return rows


def bench_rows(state):
    """(item, value, judgement) rows from the status block of the measurement firmware 0.1.1-c1."""
    b = (state or {}).get("bench")
    if not b:
        return []
    key = state.get("bench_image")
    rows = [("Firmware", state.get("bench_label") or "?", "PASS" if key else ""),
            ("Status block", "BRQ1 version %d at 0x%08X%s" % (b["version"], state.get("bench_addr") or 0,
                                                              ", mixed read" if b.get("torn") else ""), "PASS"),
            ("Up time", br.fmt_uptime(b["uptime_ms"]), ""),
            ("State", br.APP_STATE.get(b["app_state"], str(b["app_state"])), "CHECK" if b["app_state"] == 4 else ""),
            ("Carrier (set on the board)", br.CARRIER.get(b["carrier"], str(b["carrier"])), ""),
            ("Scanner mode", "on" if b["scanner_mode"] else "off", ""),
            ("Supply mode", br.POWER_MODE.get(b["power_mode"], str(b["power_mode"])),
             "PASS" if b["power_mode"] in (0, 1) else "CHECK"),
            ("microSD card", br.SD_STATE.get(b["sd_state"], str(b["sd_state"])), "PASS" if b["sd_state"] == 2 else "CHECK"),
            ("Card writes per command", "%d x 16 KiB" % b["sd_group_blocks"], "")]
    t = state.get("live_temps")
    if t:
        rows += [("Board temperature (TMP117)", "%.2f °C" % t["tmp117_c"] if t["tmp117_ok"] else "no reading", "PASS" if t["tmp117_ok"] else "CHECK"),
                 ("Air (SHT40)", "%.2f °C, %.0f %%RH" % (t["sht40_c"], t["sht40_rh"]) if t["sht40_ok"] else "no reading", "PASS" if t["sht40_ok"] else "CHECK"),
                 ("Processor die", "%.1f °C" % t["mcu_die_c"], ""),
                 ("   Temperature values", "checked: %s%s" % (t["confirmed_by"], ", not updated for %d s" % t["stale_s"] if t["stale_s"] >= 15 else ""),
                  "CHECK" if t["stale_s"] >= 15 else "")]
    elif state.get("live_temps_problem"):
        rows.append(("Live temperatures", "not shown: " + state["live_temps_problem"], "CHECK"))
    rows += battery_rows(state)
    if b["app_last_error"]:
        rows.append(("Last error of the firmware", br.rc_text(b["app_last_error"]), "CHECK"))
    rec = b["rec_state"] in (1, 2, 3) or b["app_state"] == 1
    rows += [("Recorder", br.REC_STATE.get(b["rec_state"], "?") + ("" if rec else " (last run since the reset below)"),
              "PASS" if rec and b["rec_state"] == 2 else ("CHECK" if b["rec_state"] == 4 else "")),
             ("   Folder on the card", b["session_dir"] or "none yet", ""),
             ("   Time / marks", "%d s / %d" % (b["record_seconds"], b["marks"]), ""),
             ("   Data to the card", "%s, %d blocks, segment %d" % (br.fmt_bytes(b["bytes"]), b["blocks_to_card"], b["segment"]), ""),
             ("   ADC samples", "{:,}".format(b["samples"]).replace(",", " "), ""),
             ("   Halves in / dropped", "%d / %d" % (b["halves_in"], b["halves_dropped"]), "CHECK" if b["halves_dropped"] else ""),
             ("   Samples lost / MCU dropped", "%d / %d" % (b["samples_lost"], b["mcu_dropped"]),
              "CHECK" if b["samples_lost"] or b["mcu_dropped"] else ""),
             ("   Gaps", str(b["gaps"]), "CHECK" if b["gaps"] else ""),
             ("   Buffer backlog / most", "%d / %d KiB" % (b["psram_backlog"] // 1024, b["psram_high_water"] // 1024), "")]
    if b["rec_last_error"]:
        rows.append(("   Recorder error", br.rc_text(b["rec_last_error"]), "CHECK"))
    if b["requests_done"]:
        msg = br.MSG.get(b["last_msg"], "")
        rows.append(("Last request from the PC", "%s: %s, %.1f s%s" % (br.REQ_TEXT.get(b["last_request"], "?"), br.rc_text(b["last_rc"]),
                                                                       b["last_ms"] / 1000.0, ", " + msg if msg else ""),
                     "" if b["last_rc"] == 0 else "CHECK"))
    if b["rows"]:
        rows.append(("Self-test (run %d, %.1f s)" % (b["st_runs"], b["st_ms"] / 1000.0),
                     "%d PASS, %d WARN, %d FAIL" % (b["st_pass"], b["st_warn"], b["st_fail"]), ""))
        for name, word, det, res in br.selftest_words(b):
            rows.append(("   " + name, "%s  %s" % (word, det), {1: "PASS", 3: "CHECK"}.get(res, "")))
    return rows


def battery_rows(state):
    """The firmware's battery status (s_status of battery.c), read live. On the bench, J1401 carries the bench supply."""
    bt = state.get("live_battery")
    if not bt:
        p = state.get("live_battery_problem")
        return [("Live battery", "not shown: " + p, "CHECK")] if p and p != "no address for this file" else []
    soc = "%d %%" % bt["soc_pct"] if bt["soc_pct"] <= 100 else "unknown"
    alarm = bt["low_battery"] or bt["critical"]
    if bt["vbus_present"] or abs(bt["ibat_ma"]) > 20:
        cur = "%+d mA (+ charging, - discharging)" % bt["ibat_ma"]
    else:
        cur = "not measured on battery (reads 0)"
    rows = [("Battery input (J1401)", "%.2f V, charge %s, %s" % (bt["vbat_mv"] / 1000.0, soc, br.power_tag(bt)),
             "CHECK" if alarm else "PASS"),
            ("   On the bench", "J1401 = bench supply; % is an estimate", ""),
            ("   Current", cur, ""),
            ("   System voltage (VSYS)", "%.2f V" % (bt["vsys_mv"] / 1000.0), ""),
            ("   USB (VBUS)", "%.2f V, present" % (bt["vbus_mv"] / 1000.0) if bt["vbus_present"] else "absent",
             "CHECK" if bt["vbus_present"] else ""),
            ("   Pack temperature (TS)", "unknown (TS outside the NTC range)" if bt["pack_temp_centi_c"] == br.BATT_TEMP_UNKNOWN
             else "%.1f °C (24 expected: 10 kOhm resistor)" % (bt["pack_temp_centi_c"] / 100.0), ""),
            ("   Charger die", "%.1f °C" % (bt["charger_die_centi_c"] / 100.0), ""),
            ("   Charger faults", br.fault_text(bt["faults"]), "CHECK" if bt["faults"] & 0xFFFF else "")]
    if bt["fail_count"] >= 5:
        rows.insert(1, ("   Charger", "not readable: the firmware refuses recording", "CHECK"))
    return rows


def selftest_rows(state, kit):
    """The newest self-test of the firmware log (run with the board's buttons: SELF, then RUN, or from the PC)."""
    log = (state or {}).get("log") or ""
    if not log:
        return [("Self-test", "log not read yet", "")]
    rows = kit.rb.parse_selftest(br.normalise_log(log))
    if not rows:
        return [("Self-test", "no run in the log (SELF, then RUN on the board)", "")]
    out = [("Self-test, newest run (firmware log)", "", "")]
    for name, (res, det) in rows.items():
        word = {0: "SKIP", 1: "PASS", 2: "WARN", 3: "FAIL"}.get(res, "?")
        out.append(("   " + name, "%s  %s" % (word, det), {1: "PASS", 3: "CHECK"}.get(res, "")))
    return out


def diagnosis_rows(state, kit):
    """What the read-only diagnosis found when the board does not answer as a kit firmware."""
    d = (state or {}).get("diagnosis")
    if not d:
        return [("Diagnosis", "reading the board (read only) ...", "")]
    files = kit.manifest["images"]
    extra = br.load_images()
    fl = d.get("flash")
    rows = [("Firmware in flash", files[fl]["file"] + " (kit)" if fl in files else
             extra[fl]["file"] + " (Board1 folder)" if fl in extra else (fl or "not read"),
             "PASS" if fl in files or fl in extra else "CHECK"),
            ("Version text in flash", d.get("version") or "not found", "")]
    if d.get("bench_block"):
        rows.append(("0.1.1-c1 status block", d["bench_block"], "PASS" if d["bench_block"].startswith("answers") else ""))
    for key, val in d.get("ram", []):
        rows.append(("RAM at the %s block" % files[key]["file"], val, "PASS" if val.startswith("answers") else ""))
    f = d.get("ram_fields", {}).get(fl)
    if f:
        rb = kit.rb
        running = f.get("uptime_later_s") is not None and f["uptime_later_s"] > f["uptime_s"]
        rows += [("   Processor / bus clock", "%.0f / %.0f MHz" % (f["sysclk_hz"] / 1e6, f["hclk_hz"] / 1e6),
                  "PASS" if (f["sysclk_hz"], f["hclk_hz"]) == (200000000, 100000000) else "CHECK"),
                 ("   External crystal ready", "yes" if f["hse_ready"] else "no", "PASS" if f["hse_ready"] else "CHECK"),
                 ("   Internal oscillator on", "yes" if f["hsi_on"] else "no", ""),
                 ("   Up time, 2 s apart", "%s -> %s s" % (f["uptime_s"], f.get("uptime_later_s")), "PASS" if running else "CHECK"),
                 ("   Reset cause", rb.RESET_TEXT.get(f["reset_cause"], str(f["reset_cause"])), "")]
    la = d.get("log_at")
    rows.append(("Log ring in RAM", "0x%08X, %d lines" % (la[0], d.get("log_lines", 0)) if la else "not found", "PASS" if la else ""))
    for e in d.get("errors", []):
        rows.append(("Read error", e, "CHECK"))
    return rows


def log_rows(state, kit, n=40):
    """Every line of the firmware log, newest first (read from RAM through the ST-LINK)."""
    lines = kit.rb.log_lines((state or {}).get("log") or "")
    if not lines:
        return []
    return [("Log, newest first (%d lines)" % len(lines), "", "")] + \
           [("   [%d ms]" % ms, msg, "") for ms, msg in lines[::-1][:n]]


def recording_rows(rec):
    if rec is None or not rec.loaded:
        return []
    m, hk = rec.meta, rec.hk
    rows = [("Firmware (in the recording)", m.get("fw_version"), ""),
            ("Board serial number (MCU UID)", m.get("board_uid"), ""),
            ("Carrier label of the recording", rec.carrier_text, ""),
            ("Sample rate", "%.1f kS/s" % (rec.fs / 1000.0), ""),
            ("Board temperature at the start", "%.2f °C" % m.get("board_temp_c_at_start", float("nan")), "")]
    if hk:
        f, l = hk[0], hk[-1]
        rows += [("Board temperature (TMP117)", "%.2f -> %.2f °C" % (f["tmp117_c"], l["tmp117_c"]), ""),
                 ("Air temperature (SHT40)", "%.2f -> %.2f °C, %.0f %%RH" % (f["sht40_c"], l["sht40_c"], l["rh"]), ""),
                 ("Processor die temperature", "%.2f -> %.2f °C" % (f["mcu_c"], l["mcu_c"]), ""),
                 ("Pack voltage", "%.3f V" % (l["vbat_mv"] / 1000.0), ""),
                 ("+5V_A", "%.3f V" % (l["v5a_mv"] / 1000.0), ""),
                 ("Power mode while recording", {0: "start-up", 1: "RECORD (linear regulator)", 2: "SCREEN", 3: "changing"}.get(l["power_mode"], str(l["power_mode"])), "")]
    return rows


class BoardPage(Page):
    title = "Board and temperature"
    min_size = (1100, 620)

    def __init__(self, master, app):
        super().__init__(master, app)
        left = ttk.Frame(self, style="Card.TFrame", padding=12)
        left.pack(side="left", fill="y", padx=(0, 8))
        ttk.Label(left, text="What the board reports about itself", style="CardHead.TLabel").pack(anchor="w")
        self.src = ttk.Label(left, text="", style="CardMuted.TLabel", wraplength=470, justify="left")
        self.src.pack(anchor="w", pady=(2, 8))
        from .scroll import scrolled_tree
        tf, self.tree = scrolled_tree(left, columns=("v", "j"), show="tree headings", height=14)
        self.tree.heading("#0", text="Item")
        self.tree.heading("v", text="Value")
        self.tree.heading("j", text="")
        self.tree.column("#0", width=240)
        self.tree.column("v", width=300)
        self.tree.column("j", width=56, anchor="center")
        self.tree.tag_configure("CHECK", foreground=style.BAD)
        self.tree.tag_configure("PASS", foreground="#006c10")
        tf.pack(fill="both", expand=True)
        self.diag_btn = ttk.Button(left, text="Read the board again (read only)", command=self._diagnose)
        self.controls = BenchControls(left, app)

        right = ttk.Frame(self, style="Card.TFrame", padding=12)
        right.pack(side="left", fill="both", expand=True)
        self.tiles_src = ttk.Label(right, text="", style="CardMuted.TLabel")
        self.tiles_src.pack(anchor="w")
        tiles = ttk.Frame(right, style="Card.TFrame")
        tiles.pack(fill="x")
        self.tiles = {}
        for key, label in (("board", "Board (TMP117)"), ("air", "Air (SHT40)"), ("mcu", "Processor die"), ("margin", "Margin to 70 °C")):
            f = ttk.Frame(tiles, style="Card.TFrame", padding=(0, 0, 22, 0))
            f.pack(side="left")
            ttk.Label(f, text=label, style="CardMuted.TLabel").pack(anchor="w")
            lab = ttk.Label(f, text="--", style="Big.TLabel")
            lab.pack(anchor="w")
            self.tiles[key] = lab
        self.fig, self.canvas = figure(right, 8, 5)
        self._drawn = None

    def _diagnose(self):
        if self.app.link is not None:
            self.app.link.submit("diagnose")
            self.src.configure(text="Reading the board (read only) ...")

    def on_recording(self):
        self._drawn = None
        self.on_tick()

    def on_show(self):
        self._drawn = None
        self.on_tick()

    def _fill(self, rows):
        self.tree.delete(*self.tree.get_children())
        for item, val, j in rows:
            self.tree.insert("", "end", text=item, values=(val, j), tags=(j,) if j else ())

    def on_tick(self):
        st, temps = self.app.live_state()
        live = st and st.get("connected") and st.get("snap") and st.get("image") in ("bench", "storage")
        bench = st and st.get("connected") and st.get("image") == "bench_req" and st.get("bench")
        if self.app.link is not None and not bench:
            self.diag_btn.pack(fill="x", pady=(8, 0))
        else:
            self.diag_btn.pack_forget()
        if bench:
            self.controls.pack(fill="x", pady=(10, 0))
            self.controls.on_tick(st)
            self._fill(bench_rows(st) + log_rows(st, self.app.kit))
            self.src.configure(text="Live from the board through the ST-LINK: the status block of the measurement "
                                    "firmware, read every 2 to 3 s (log, temperatures and battery about every 5 s).")
            self._bench_plot(st)
            return
        self.controls.pack_forget()
        if self.app.link is not None and st and not live and (st.get("diagnosis") or st.get("image") == "not in the kit"
                                                               or "not as any firmware" in (st.get("error") or "")):
            rows = diagnosis_rows(st, self.app.kit) + (selftest_rows(st, self.app.kit) + log_rows(st, self.app.kit) if st.get("log") else [])
            self._fill(rows)
            d = st.get("diagnosis") or {}
            self.src.configure(text=(d.get("advice") or "The board answers, but not as any firmware of the kit. Reading it (read only) ...")
                               + "  Nothing was written to the board.")
            rec = self.app.rec
            if rec is not None and rec.loaded and self._drawn != ("rec", rec.key):
                self._rec_plot(rec)
                self._drawn = ("rec", rec.key)
            return
        if live:
            rows = live_rows(st, self.app.kit)
            if st.get("relaxed"):
                rows = diagnosis_rows(st, self.app.kit) + [("Values of the firmware, read only", "", "")] + rows
                self.src.configure(text="READ ONLY: " + ((st.get("diagnosis") or {}).get("advice") or "the kit's identity check fails."))
            else:
                self.src.configure(text=("SIMULATED board: rehearsal values, not a measurement." if self.app.simulated else
                                         "Live from the board through the ST-LINK (read only, every 1.5 s)."))
            self._fill(rows)
            self._live_plot(temps)
            return
        rec = self.app.rec
        if st and st.get("connected") and st.get("image") == "measure":
            note = "The measurement firmware runs: it gives only its log, not these values. "
        elif self.app.link is not None:
            note = "No live values yet (%s). " % ((st or {}).get("error") or "connecting")
        else:
            note = ""
        if rec is not None and rec.loaded:
            self.src.configure(text=note + "Values from recording %s (made on the board, read from its card)." % rec.name)
            if self._drawn != ("rec", rec.key):
                self._fill(recording_rows(rec))
                self._rec_plot(rec)
                self._drawn = ("rec", rec.key)
        else:
            self.src.configure(text=note + "Open a recording, or choose Live board or Simulated board at the top.")

    def _tile(self, key, val, fmt="%.1f °C"):
        self.tiles[key].configure(text=(fmt % val) if val is not None else "--")

    def _rec_plot(self, rec):
        self.tiles_src.configure(text="From recording %s (at its end), not live" % rec.name)
        hk = rec.hk_series()
        fig = self.fig
        fig.clear()
        if not hk:
            self.canvas.draw_idle()
            return
        ax = fig.add_subplot(1, 1, 1)
        ax.plot(hk["t"], hk["tmp117_c"], color=style.S1, label="Board (TMP117)")
        ax.plot(hk["t"], hk["sht40_c"], color=style.S2, label="Air (SHT40)")
        ax.plot(hk["t"], hk["mcu_c"], color=style.S3, label="Processor die")
        for y, name, col in ((hk["tmp117_c"][-1], "board", style.S1), (hk["sht40_c"][-1], "air", style.S2), (hk["mcu_c"][-1], "die", style.S3)):
            ax.annotate("%.1f °C" % y, (hk["t"][-1], y), xytext=(6, 0), textcoords="offset points", va="center", fontsize=8.5, color=style.INK)
        ax.set_xlabel("seconds from the start of the recording")
        ax.set_ylabel("°C")
        ax.set_title("Temperatures while the board recorded (%s)" % rec.name)
        ax.legend(loc="upper left", ncol=3)
        ax.set_xlim(hk["t"][0], hk["t"][-1] * 1.08)
        rise = hk["tmp117_c"][-1] - hk["tmp117_c"][0]
        ax.text(0.99, 0.02, "board +%.1f °C in %.0f s: the board was still warming up" % (rise, hk["t"][-1]) if rise > 1 else "",
                transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, color=style.INK2)
        fig.tight_layout()
        self.canvas.draw_idle()
        self._tile("board", hk["tmp117_c"][-1])
        self._tile("air", hk["sht40_c"][-1])
        self._tile("mcu", hk["mcu_c"][-1])
        self._tile("margin", LIMIT_OFF_C - hk["tmp117_c"][-1])

    def _bench_plot(self, st):
        """Temperatures of the measurement firmware: live from its temperature task when the Board1 file is confirmed,
        else from its self-test (row TEMPS)."""
        if st.get("live_temps"):
            self._bench_live_plot(st)
            return
        pts = br.selftest_temps(st.get("log"), self.app.kit.rb.log_lines)
        b = st["bench"]
        newest = next((br.temps_from_detail(det) for name, _r, det in b.get("rows", []) if name == "TEMPS"), None)
        key = ("bench", tuple(pts), newest)
        if self._drawn == key:
            return
        self._drawn = key
        self.tiles_src.configure(text="Live board: temperatures from its self-test" + (
            " (live values not shown: %s)" % st["live_temps_problem"] if st.get("live_temps_problem") else ""))
        last = (pts[-1][1:] if pts else None) or newest
        self._tile("board", last[0] if last else None)
        self._tile("air", last[1] if last else None)
        self._tile("mcu", None)
        self._tile("margin", LIMIT_OFF_C - last[0] if last else None)
        fig = self.fig
        fig.clear()
        ax = fig.add_subplot(1, 1, 1)
        if pts:
            t = np.array([p[0] / 60000.0 for p in pts])
            ax.plot(t, [p[1] for p in pts], "o-", color=style.S1, ms=7, lw=1.5, label="Board (TMP117)")
            air = [(x, p[2]) for x, p in zip(t, pts) if p[2] is not None]
            if air:
                ax.plot([a[0] for a in air], [a[1] for a in air], "s-", color=style.S2, ms=7, lw=1.5, label="Air (SHT40)")
            ax.annotate("%.2f °C" % pts[-1][1], (t[-1], pts[-1][1]), xytext=(8, 0), textcoords="offset points", va="center", fontsize=9)
            ax.set_xlim(min(t) - 1, max(t) + max(2.0, 0.15 * (max(t) - min(t))))
            ys = [p[1] for p in pts] + [a[1] for a in air]
            ax.set_ylim(min(min(ys) - 2, 18), max(max(ys) + 3, 32))
            ax.legend(loc="upper left", ncol=2)
            ax.set_xlabel("board time, minutes since its last reset")
            ax.set_ylabel("°C")
            ax.set_title("Temperatures at each self-test (live board)")
        else:
            ax.axis("off")
            ax.text(0.02, 0.62, "No self-test in the board's log yet.", fontsize=12, color=style.INK, transform=ax.transAxes)
            ax.text(0.02, 0.48, "The measurement firmware reports its temperatures to the PC only in the self-test.\n"
                                "Press 'Run the self-test' (left): each run adds one point here.",
                    fontsize=9.5, color=style.INK2, transform=ax.transAxes, va="top")
        fig.tight_layout()
        self.canvas.draw_idle()

    def _bench_live_plot(self, st):
        ser, t = st.get("temp_series") or {}, st["live_temps"]
        key = ("bench_live", tuple(len(v) for v in ser.values()), t["stale_s"] >= 15)
        if self._drawn == key:
            return
        self._drawn = key
        self.tiles_src.configure(text="Live from the board: its temperature task (every 1 s), read about every 5 s")
        self._tile("board", t["tmp117_c"] if t["tmp117_ok"] else None)
        self._tile("air", t["sht40_c"] if t["sht40_ok"] else None)
        self._tile("mcu", t["mcu_die_c"])
        self._tile("margin", LIMIT_OFF_C - t["tmp117_c"] if t["tmp117_ok"] else None)
        fig = self.fig
        fig.clear()
        ax = fig.add_subplot(1, 1, 1)
        t0 = min((v[0][0] for v in ser.values() if v), default=None)
        lo, hi = 20.0, 30.0
        for k, name, col in (("board", "Board (TMP117)", style.S1), ("air", "Air (SHT40)", style.S2), ("die", "Processor die", style.S3)):
            pts = ser.get(k) or []
            if not pts or t0 is None:
                continue
            x = np.array([p[0] - t0 for p in pts])
            y = np.array([p[1] for p in pts])
            ax.plot(x, y, color=col, label=name, marker="o" if len(pts) < 20 else None, ms=4)
            ax.annotate("%.1f °C" % y[-1], (x[-1], y[-1]), xytext=(6, 0), textcoords="offset points", va="center", fontsize=8.5)
            lo, hi = min(lo, y.min() - 2), max(hi, y.max() + 2)
        top = max(hi, LIMIT_OFF_C + 3) if hi > 55 else hi
        ax.set_ylim(lo, top)
        if top > LIMIT_OFF_C:
            ax.axhline(LIMIT_OFF_C, color=style.BAD, lw=1.2, ls="--")
            ax.text(0, LIMIT_OFF_C, " screen off above 70 °C", va="bottom", fontsize=8.5, color=style.BAD)
        xmax = max((p[0] - t0 for v in ser.values() for p in v), default=0) if t0 else 0
        ax.set_xlim(0, max(60.0, xmax * 1.12))
        ax.legend(loc="upper left", ncol=3)
        ax.set_title("Temperatures, live from the board")
        ax.set_xlabel("seconds since connecting")
        ax.set_ylabel("°C")
        ax.text(0.99, 0.02, "checked: " + t["confirmed_by"] + ("   NOT UPDATED for %d s" % t["stale_s"] if t["stale_s"] >= 15 else ""),
                transform=ax.transAxes, ha="right", fontsize=8, color=style.BAD if t["stale_s"] >= 15 else style.INK2)
        fig.tight_layout()
        self.canvas.draw_idle()

    def _live_plot(self, temps):
        self.tiles_src.configure(text="Live from the board" + ("  (SIMULATED)" if self.app.simulated else ""))
        fig = self.fig
        fig.clear()
        ax = fig.add_subplot(1, 1, 1)
        if temps:
            t0 = temps[0][0]
            t = np.array([x[0] - t0 for x in temps])
            y = np.array([x[1] for x in temps])
            ax.plot(t, y, color=style.S1, label="Board (TMP117), live")
            ax.annotate("%.2f °C" % y[-1], (t[-1], y[-1]), xytext=(6, 0), textcoords="offset points", va="center", fontsize=9)
            lo, hi = min(y.min(), 20.0), max(y.max() + 2.0, 30.0)
            ax.set_ylim(lo, max(hi, LIMIT_OFF_C + 3) if y.max() > 55 else hi)
            if y.max() > 55:
                ax.axhline(LIMIT_OFF_C, color=style.BAD, lw=1.2, ls="--")
                ax.text(t[0], LIMIT_OFF_C, " screen off above 70 °C", va="bottom", fontsize=8.5, color=style.BAD)
            ax.set_xlim(0, max(30.0, t[-1] * 1.1))
            self._tile("board", y[-1])
            self._tile("margin", LIMIT_OFF_C - y[-1])
        self._tile("air", None)
        self._tile("mcu", None)
        ax.set_title("Board temperature, live" + ("  (SIMULATED)" if self.app.simulated else ""))
        ax.set_xlabel("seconds since connecting")
        ax.set_ylabel("°C")
        ax.text(0.01, 0.02, "Air and processor temperatures are on the board's own screen, not in the block the PC reads.",
                transform=ax.transAxes, fontsize=8, color=style.INK2)
        fig.tight_layout()
        self.canvas.draw_idle()
        self._drawn = "live"
