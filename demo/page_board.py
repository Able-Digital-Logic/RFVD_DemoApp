"""Page 2: what the board reports about itself (E6 data) and its temperatures."""
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

from . import style
from .app import Page, figure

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


def selftest_rows(state, kit):
    """The newest self-test of the firmware log (run with the board's buttons: SELF, then RUN)."""
    log = (state or {}).get("log") or ""
    if not log:
        return [("Self-test", "log not read yet", "")]
    rows = kit.rb.parse_selftest(log)
    if not rows:
        return [("Self-test", "no run in the log (SELF, then RUN on the board)", "")]
    out = [("Self-test, newest run (firmware log)", "", "")]
    for name, (res, det) in rows.items():
        word = {0: "SKIP", 1: "PASS", 2: "WARN", 3: "FAIL"}.get(res, "?")
        out.append(("   " + name, "%s  %s" % (word, det), {1: "PASS", 3: "CHECK"}.get(res, "")))
    return out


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
        self.tree.column("#0", width=230)
        self.tree.column("v", width=250)
        self.tree.column("j", width=56, anchor="center")
        self.tree.tag_configure("CHECK", foreground=style.BAD)
        self.tree.tag_configure("PASS", foreground="#006c10")
        tf.pack(fill="both", expand=True)

        right = ttk.Frame(self, style="Card.TFrame", padding=12)
        right.pack(side="left", fill="both", expand=True)
        tiles = ttk.Frame(right, style="Card.TFrame")
        tiles.pack(fill="x")
        self.tiles = {}
        for key, label in (("board", "Board (TMP117)"), ("air", "Air (SHT40)"), ("mcu", "Processor die"), ("margin", "Below the 70 °C screen-off limit")):
            f = ttk.Frame(tiles, style="Card.TFrame", padding=(0, 0, 28, 0))
            f.pack(side="left")
            ttk.Label(f, text=label, style="CardMuted.TLabel").pack(anchor="w")
            lab = ttk.Label(f, text="--", style="Big.TLabel")
            lab.pack(anchor="w")
            self.tiles[key] = lab
        self.fig, self.canvas = figure(right, 8, 5)
        self._drawn = None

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
        if live:
            self._fill(live_rows(st, self.app.kit))
            self.src.configure(text=("SIMULATED board: rehearsal values, not a measurement." if self.app.simulated else
                                     "Live from the board through the ST-LINK (read only, every 1.5 s)."))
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

    def _live_plot(self, temps):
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
