"""Page 5: the calibration process in five panels, for an audience.

1 Why calibrate   2 Known levels in   3 Fit a straight line   4 Check the line   5 Use it

Data: the steps found in the recording, and the levels file typed from the experiment card (a recording
does not store the frequency, the levels or the meter readings). The line fit and its pass rule are the
kit's. Every model value is labelled MODEL."""
import tkinter as tk
from tkinter import messagebox, ttk

import numpy as np
from matplotlib.patches import FancyBboxPatch

from . import calc, style
from .app import Page, figure

PANELS = ["1  Why calibrate", "2  Known levels in", "3  Fit a straight line", "4  Check the line", "5  Use it"]
CAPTIONS = [
    "Every board's detector answers a little differently. So each board gets its own straight line from the RF "
    "voltage at its port to the value it records. A known level goes in, the board records it, and the line "
    "between the two later turns any recording into volts. J701 is a 50 ohm port, so the generator alone sets its "
    "level. J702, the probe port, takes almost no power: a power meter on the tee says what voltage is there.",
    "One recording holds everything: RF off, the levels from the lowest to the highest at one MRI frequency, RF off, "
    "the same levels at the other frequency, RF off. The app finds the steady stretches by itself. Each level is "
    "counted from the RF-off stretch just before its run. A recording does not store the levels: they come from the card.",
    "Each step becomes one point: the voltage at the port against the rise the board recorded. Filled points build "
    "the line; hollow points are held back to test it (the firmware's own rule: every other level). The dashed "
    "line is the circuit MODEL, for comparison only.",
    "The held-back points show how well the line predicts levels it never saw. The firmware's pass rule: within "
    "0.2 dB from 0.3 V up, within 1 dB below 0.3 V. The shaded band is that rule.",
    "With the line, the board's recordings read in volts. Here the line converts the held-back levels, which it did "
    "not use, and compares them with what was applied. It shows that the conversion is consistent; it cannot show "
    "that the meter or generator is right.",
]


class LevelsDialog(tk.Toplevel):
    def __init__(self, page, cfg):
        super().__init__(page)
        self.page, self.cfg = page, cfg
        self.title("Levels of this recording")
        self.configure(padx=14, pady=12)
        self.transient(page.winfo_toplevel())
        ttk.Label(self, text="Type what the card says for this recording. The recording itself does not store it.",
                  style="Muted.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 10))
        self.port = tk.StringVar(value=cfg.get("port", "J701"))
        self.known = tk.StringVar(value=cfg.get("level_known_from", "generator setting"))
        self.pad = tk.StringVar(value=str(cfg.get("pad_db", 0.0)))
        self.warm = tk.StringVar(value=str(cfg.get("warmup_min", "")))
        self.note = tk.StringVar(value=cfg.get("note", ""))
        r = 1
        ttk.Label(self, text="Port").grid(row=r, column=0, sticky="w")
        ttk.Combobox(self, textvariable=self.port, values=["J701", "J702"], width=8, state="readonly").grid(row=r, column=1, sticky="w")
        ttk.Label(self, text="J701 = calibration port (E12); J702 = probe port through the tee (E13)", style="Muted.TLabel").grid(row=r, column=2, columnspan=2, sticky="w")
        r += 1
        ttk.Label(self, text="Level known from").grid(row=r, column=0, sticky="w")
        ttk.Combobox(self, textvariable=self.known, values=["generator setting", "power meter"], width=18, state="readonly").grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(self, text="Attenuator in front of the meter (dB)").grid(row=r, column=0, sticky="w")
        ttk.Entry(self, textvariable=self.pad, width=10).grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(self, text="Minutes the board was on before the recording").grid(row=r, column=0, sticky="w")
        ttk.Entry(self, textvariable=self.warm, width=10).grid(row=r, column=1, sticky="w")
        self.rows = []
        for i in range(2):
            run = (cfg.get("runs") or [{}, {}])[i] if i < len(cfg.get("runs") or []) else {"carrier": "128" if i else "64", "levels_dbm": [], "meter_dbm": []}
            r += 1
            ttk.Label(self, text="Run %d" % (i + 1), font=style.UI_BOLD).grid(row=r, column=0, sticky="w", pady=(10, 0))
            car = tk.StringVar(value=calc.CARRIER_NAME.get(run.get("carrier", "64")))
            ttk.Combobox(self, textvariable=car, values=list(calc.CARRIER_NAME.values()), width=18, state="readonly").grid(row=r, column=1, sticky="w", pady=(10, 0))
            r += 1
            ttk.Label(self, text="  Levels set (dBm, lowest first)").grid(row=r, column=0, sticky="w")
            lv = tk.StringVar(value=", ".join("%g" % x for x in run.get("levels_dbm", [])))
            ttk.Entry(self, textvariable=lv, width=60).grid(row=r, column=1, columnspan=3, sticky="we")
            r += 1
            ttk.Label(self, text="  Meter readings (dBm, optional)").grid(row=r, column=0, sticky="w")
            mt = tk.StringVar(value=", ".join("%g" % x for x in run.get("meter_dbm", []) if x not in (None, "")))
            ttk.Entry(self, textvariable=mt, width=60).grid(row=r, column=1, columnspan=3, sticky="we")
            self.rows.append((car, lv, mt))
        r += 1
        ttk.Label(self, text="Note").grid(row=r, column=0, sticky="w", pady=(10, 0))
        ttk.Entry(self, textvariable=self.note, width=60).grid(row=r, column=1, columnspan=3, sticky="we", pady=(10, 0))
        r += 1
        b = ttk.Frame(self)
        b.grid(row=r, column=0, columnspan=4, sticky="e", pady=(14, 0))
        ttk.Button(b, text="Fill with the kit's list (-4 dBm in 3 dB steps)", command=self._kit_list).pack(side="left", padx=4)
        ttk.Button(b, text="Save", style="Accent.TButton", command=self._save).pack(side="left", padx=4)
        ttk.Button(b, text="Cancel", command=self.destroy).pack(side="left", padx=4)

    def _kit_list(self):
        lv = ", ".join("%g" % x for x in self.page.app.kit.ra.level_list(17.0))
        for _car, v, _m in self.rows:
            v.set(lv)

    @staticmethod
    def _nums(text):
        out = []
        for tok in text.replace(";", ",").split(","):
            tok = tok.strip()
            if tok:
                out.append(float(tok))
        return out

    def _save(self):
        try:
            runs = []
            inv = {v: k for k, v in calc.CARRIER_NAME.items()}
            for car, lv, mt in self.rows:
                levels = self._nums(lv.get())
                if not levels:
                    continue
                if any(b <= a for a, b in zip(levels, levels[1:])):
                    raise ValueError("the levels of a run must rise, lowest first")
                meter = self._nums(mt.get())
                if meter and len(meter) != len(levels):
                    raise ValueError("give one meter reading per level, or none")
                runs.append({"carrier": inv.get(car.get(), "64"), "levels_dbm": levels, "meter_dbm": meter})
            cfg = {"confirmed": True, "port": self.port.get(), "level_known_from": self.known.get(),
                   "pad_db": float(self.pad.get() or 0), "warmup_min": self.warm.get().strip(), "note": self.note.get(), "runs": runs}
        except ValueError as e:
            messagebox.showerror("Levels", str(e), parent=self)
            return
        self.page.save_levels(cfg)
        self.destroy()


class CalPage(Page):
    title = "Calibration"
    min_size = (1150, 700)

    def __init__(self, master, app):
        super().__init__(master, app)
        self.panel = 0
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.step_btns = []
        ttk.Button(top, text="<", width=3, command=lambda: self.go(self.panel - 1)).pack(side="left")
        for i, name in enumerate(PANELS):
            b = tk.Button(top, text=name, relief="flat", font=style.UI_BOLD, padx=12, pady=6, command=lambda k=i: self.go(k))
            b.pack(side="left", padx=2)
            self.step_btns.append(b)
        ttk.Button(top, text=">", width=3, command=lambda: self.go(self.panel + 1)).pack(side="left")
        self.strip = tk.Label(self, text="", anchor="w", justify="left", bg=style.SURFACE, fg=style.INK2, font=style.UI_SMALL, padx=10, pady=6)
        self.strip.pack(fill="x", pady=(6, 0))
        self.warn = tk.Label(self, text="", anchor="w", justify="left", bg="#fff4e5", fg=style.INK, font=style.UI_FONT, padx=10, pady=6)
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, pady=(6, 0))
        self.body = body
        side = ttk.Frame(body, style="Card.TFrame", padding=12)
        side.pack(side="right", fill="y", padx=(8, 0))
        self.cap_title = ttk.Label(side, text="", style="CardHead.TLabel")
        self.cap_title.pack(anchor="w")
        self.cap = ttk.Label(side, text="", style="Card.TLabel", wraplength=300, justify="left")
        self.cap.pack(anchor="w", pady=(6, 14))
        ttk.Button(side, text="Levels of this recording...", command=self.edit_levels).pack(fill="x")
        ttk.Label(side, text="Step sensitivity (µV)", style="CardMuted.TLabel").pack(anchor="w", pady=(16, 0))
        sc = ttk.Scale(side, from_=10, to=200, variable=app.sens, command=lambda e: self._sens_changed())
        sc.pack(fill="x")
        self.sens_lab = ttk.Label(side, text="", style="CardMuted.TLabel")
        self.sens_lab.pack(anchor="w")
        self.facts = ttk.Label(side, text="", style="Card.TLabel", wraplength=300, justify="left")
        self.facts.pack(anchor="w", pady=(16, 0))
        figf = ttk.Frame(body, style="Card.TFrame", padding=6)
        figf.pack(side="left", fill="both", expand=True)
        self.fig, self.canvas = figure(figf, 9, 6)
        self._pending = None
        self.go(0)

    # ------------------------------------------------------------------ data
    def cfg(self):
        rec = self.app.rec
        if rec is None:
            return None
        return calc.load_levels(self.app.data_dir, rec.name, self.app.kit)

    def save_levels(self, cfg):
        calc.save_levels(self.app.data_dir, self.app.rec.name, cfg)
        self.redraw()

    def edit_levels(self):
        if self.app.rec is None:
            messagebox.showinfo("Levels", "Open a recording first.")
            return
        LevelsDialog(self, self.cfg())

    def analysis(self):
        rec, kit = self.app.rec, self.app.kit
        st = rec.steps(self.app.sens.get())
        cfg = self.cfg()
        out = {"steps": st, "cfg": cfg, "paired": None, "fits": []}
        if cfg and cfg.get("confirmed"):
            out["paired"] = calc.pair_runs(kit, st["runs"], cfg)
            out["fits"] = [calc.fit(kit, r["points"]) for r in out["paired"]]
        return out

    def _sens_changed(self):
        self.sens_lab.configure(text="%.0f µV: a stretch is a new level when it moves more than this" % self.app.sens.get())
        if self._pending:
            self.after_cancel(self._pending)
        self._pending = self.after(400, self.redraw)

    # ------------------------------------------------------------------ navigation
    def go(self, k):
        self.panel = max(0, min(len(PANELS) - 1, k))
        for i, b in enumerate(self.step_btns):
            b.configure(bg=style.S1 if i == self.panel else "#e9e9e9", fg="white" if i == self.panel else style.INK,
                        activebackground=style.S1)
        self.cap_title.configure(text=PANELS[self.panel][3:])
        self.cap.configure(text=CAPTIONS[self.panel])
        self._sens_changed()
        self.redraw()

    def on_recording(self):
        self.redraw()

    def on_show(self):
        self.redraw()

    # ------------------------------------------------------------------ drawing
    def redraw(self):
        fig = self.fig
        fig.clear()
        rec = self.app.rec
        if self.panel == 0:
            self._p1()
            self._strip(None)
        elif rec is None:
            ax = fig.add_subplot(1, 1, 1)
            ax.axis("off")
            ax.text(0.02, 0.6, "Open a recording to see this panel.", fontsize=12, color=style.INK2)
            self._strip(None)
        else:
            an = self.analysis()
            self._strip(an)
            [None, self._p2, self._p3, self._p4, self._p5][self.panel](an)
        self.canvas.draw_idle()

    def _strip(self, an):
        rec = self.app.rec
        if rec is None:
            self.strip.configure(text="No recording loaded.")
            self.warn.pack_forget()
            return
        hk = rec.hk
        cfg = (an or {}).get("cfg") or self.cfg() or {}
        warm = cfg.get("warmup_min") or "not typed"
        t = "Board %s   |   recording %s, %s   |   board %.1f -> %.1f °C while recording   |   warm-up before: %s min   |   level known from: %s   |   port %s" % (
            rec.meta.get("board_uid"), rec.name, rec.carrier_text, hk[0]["tmp117_c"] if hk else float("nan"),
            hk[-1]["tmp117_c"] if hk else float("nan"), warm,
            cfg.get("level_known_from", "--") if cfg.get("confirmed") else "not typed yet", cfg.get("port", "--") if cfg.get("confirmed") else "--")
        self.strip.configure(text=t)
        if cfg and not cfg.get("confirmed"):
            self.warn.configure(text="The levels of this recording are not typed yet (button 'Levels of this recording'). "
                                     "Panels 3 to 5 need them: the recording does not store them.")
            self.warn.pack(fill="x", before=self.body)
        else:
            self.warn.pack_forget()
        f = []
        if an:
            for i, run in enumerate(an["steps"]["runs"]):
                f.append("Run %d: %d steps, %+.3f to %+.3f mV" % (i + 1, len(run), run[0]["rise"] * 1e3, run[-1]["rise"] * 1e3))
            if an.get("paired"):
                for i, pr in enumerate(an["paired"]):
                    if pr["unresolved"]:
                        f.append("Run %d: %d low level(s) made no visible step: %s dBm" % (i + 1, len(pr["unresolved"]), ", ".join("%g" % x for x in pr["unresolved"])))
                    if pr["extra"]:
                        f.append("Run %d: %d more steps than levels: lower the sensitivity" % (i + 1, pr["extra"]))
        self.facts.configure(text="\n".join(f))

    # ---- panel 1: why
    def _box(self, ax, x, y, w, h, text, fc="#eef4fc", ec=style.S1, fs=9.5, bold=False):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.01,rounding_size=0.015", fc=fc, ec=ec, lw=1.4))
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=style.INK, fontweight="bold" if bold else "normal")

    def _arrow(self, ax, x0, y0, x1, y1, text=""):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="-|>", color=style.INK2, lw=1.4))
        if text:
            ax.text((x0 + x1) / 2, (y0 + y1) / 2 + 0.025, text, ha="center", fontsize=8, color=style.INK2)

    def _p1(self):
        ax = self.fig.add_axes([0.02, 0.02, 0.96, 0.96])
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.axis("off")
        ax.text(0.0, 0.97, "A known RF level goes in, the board records it, a straight line joins the two",
                fontsize=13, fontweight="bold", va="top")
        bw, bh = 0.15, 0.09
        # E12: calibration port
        ya = 0.70
        ax.text(0.0, ya + bh + 0.04, "E12  calibration port J701 (50 ohm): the generator alone sets the level", fontsize=9.5, color=style.INK2)
        self._box(ax, 0.012, ya, bw, bh, "RF generator\n63.87 or 127.73 MHz", fs=8.5)
        self._box(ax, 0.24, ya, 0.11, bh, "J701\n50 ohm", bold=True)
        self._arrow(ax, bw + 0.012, ya + bh / 2, 0.24, ya + bh / 2)
        ax.text((bw + 0.24) / 2, ya - 0.035, "level in dBm", ha="center", fontsize=8, color=style.INK2)
        # E13: probe port
        yb = 0.40
        ax.text(0.0, yb + bh + 0.04, "E13  probe port J702: almost no load, so a meter on the tee gives the voltage", fontsize=9.5, color=style.INK2)
        self._box(ax, 0.012, yb, bw, bh, "RF generator", fs=8.5)
        self._box(ax, 0.22, yb, 0.10, bh, "SMA tee")
        self._box(ax, 0.39, yb, 0.11, bh, "J702\nprobe port", bold=True)
        self._box(ax, 0.22, yb - 0.24, 0.10, bh, "power meter\n50 ohm", fc="#fff1e8", ec=style.S2, fs=8.5)
        self._arrow(ax, bw + 0.012, yb + bh / 2, 0.22, yb + bh / 2)
        self._arrow(ax, 0.32, yb + bh / 2, 0.39, yb + bh / 2)
        self._arrow(ax, 0.27, yb, 0.27, yb - 0.24 + bh)
        ax.text(0.285, yb - 0.08, "reading in dBm", fontsize=8, color=style.INK2, va="center")
        # the board's chain, on the right
        xc, cw = 0.66, 0.15
        chain = [(0.66, "detector U702"), (0.50, "ADC, 740 kS/s"), (0.34, "microSD recording")]
        for y, label in chain:
            self._box(ax, xc, y, cw, bh, label, fc="#e8f8f4", ec=style.S3, fs=9)
        for (y0, _a), (y1, _b) in zip(chain, chain[1:]):
            self._arrow(ax, xc + cw / 2, y0, xc + cw / 2, y1 + bh)
        self._arrow(ax, 0.35, ya + bh / 2, xc, 0.66 + bh * 0.70)
        self._arrow(ax, 0.50, yb + bh / 2, xc, 0.66 + bh * 0.25)
        ax.text(xc + cw + 0.015, 0.66 + bh / 2, "turns the RF amplitude\ninto a DC voltage X", fontsize=8, color=style.INK2, va="center")
        ax.text(xc + cw + 0.015, 0.34 + bh / 2, "read on the PC", fontsize=8, color=style.INK2, va="center")
        # what comes out
        ax.text(0.40, 0.21, "What comes out, for each MRI frequency:", fontsize=10, fontweight="bold")
        for i, line in enumerate(["slope and intercept of the board's own line",
                                  "the range of levels the line is good for",
                                  "K, the ratio of the two ports: later checks need only J701",
                                  "the calibration stays on the PC; nothing is written to the board"]):
            ax.text(0.41, 0.155 - i * 0.045, "-  " + line, fontsize=9, color=style.INK)

    # ---- panel 2: the staircase
    def _p2(self, an):
        rec = self.app.rec
        fig = self.fig
        gs = fig.add_gridspec(2, 1, height_ratios=[3.2, 1], hspace=0.25)
        ax = fig.add_subplot(gs[0])
        t, x = rec.t, rec.x * 1e3
        ax.plot(t, x, color="#9a9a9a", lw=0.9, label="X, mean of 10 ms")
        paired = an.get("paired")
        for st in an["steps"]["stretches"]:
            if st["rf_off"]:
                ax.axvspan(st["t0"], st["t1"], color="#ececec", lw=0, zorder=0)
        for i, run in enumerate(an["steps"]["runs"]):
            pr = paired[i] if paired and i < len(paired) else None
            car = pr["carrier"] if pr else None
            col = style.CARRIER_COLOUR.get(car, (style.S1, style.S2, style.S3)[i % 3])
            for j, p in enumerate(run):
                ax.hlines(p["mean"] * 1e3, p["t0"], p["t1"], color=col, lw=4)
                lab = "%+.0f µV" % (p["rise"] * 1e6)
                if pr:
                    k = j - (len(run) - len(pr["points"]))
                    if 0 <= k < len(pr["points"]):
                        q = pr["points"][k]
                        lab = "%g dBm\n%+.0f µV" % (q["dbm"], p["rise"] * 1e6)
                ax.annotate(lab, ((p["t0"] + p["t1"]) / 2, p["mean"] * 1e3), xytext=(0, 7), textcoords="offset points",
                            ha="center", fontsize=7.5, color=style.INK)
            name = calc.CARRIER_NAME.get(car, "run %d" % (i + 1)) if car else "run %d" % (i + 1)
            ax.plot([], [], color=col, lw=4, label=name)
        from matplotlib.patches import Patch
        handles, labels = ax.get_legend_handles_labels()
        handles.append(Patch(facecolor="#e6e6e6", edgecolor="#c2c2c2", label="RF off"))
        ax.set_ylabel("X (mV)")
        ax.set_title("The board's reading while the levels were stepped up" + ("" if paired else "  (levels not typed yet)"))
        ax.legend(handles=handles, loc="upper left", fontsize=8.5)
        ax.set_xlim(t[0], t[-1])
        hk = rec.hk_series()
        ax2 = fig.add_subplot(gs[1], sharex=ax)
        if hk:
            ax2.plot(hk["t"], hk["tmp117_c"], color=style.S3, label="board temperature")
            ax2.legend(loc="upper left", fontsize=8)
        ax2.set_ylabel("°C")
        ax2.set_xlabel("seconds from the start of the recording")
        fig.subplots_adjust(left=0.07, right=0.98, top=0.94, bottom=0.09)

    # ---- panel 3: the line
    def _p3(self, an):
        fig, kit = self.fig, self.app.kit
        ax = fig.add_subplot(1, 1, 1)
        paired, cfg = an.get("paired"), an.get("cfg") or {}
        if not paired:
            for i, run in enumerate(an["steps"]["runs"]):
                col = (style.S1, style.S2, style.S3)[i % 3]
                r = [p["rise"] * 1e3 for p in run]
                ax.plot(range(1, len(r) + 1), r, "o-", color=col, label="run %d" % (i + 1))
            ax.set_yscale("log")
            from matplotlib.ticker import FuncFormatter, LogLocator, MaxNLocator, NullFormatter
            ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: "%g" % v))
            ax.yaxis.set_minor_formatter(NullFormatter())
            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
            ax.set_xlabel("step number in the run (lowest visible step = 1)")
            ax.set_ylabel("rise above RF off (mV)")
            ax.set_title("Rise of each step. Type the levels to place them on a voltage axis.")
            ax.legend()
            fig.tight_layout()
            return
        port = cfg.get("port", "J701")
        allv, allm, allr = [], [], []
        far = False
        for pr in paired:                      # is the model far above the measurement? then it gets a note, not a line
            if pr["points"]:
                top = max(pr["points"], key=lambda q: q["v"])
                mm = calc.model_rise(kit, port, pr["carrier"], top["v"])
                if top["rise"] > 0 and mm > 10 * top["rise"]:
                    far = max(far or 0, 20 * np.log10(mm / top["rise"]))
        for pr, ft in zip(paired, an["fits"]):
            if not pr["points"]:
                continue
            c = pr["carrier"]
            col = style.CARRIER_COLOUR.get(c, style.S1)
            v = np.array([p["v"] for p in pr["points"]])
            r = np.array([p["rise"] for p in pr["points"]]) * 1e3
            held = (ft or {}).get("held") or [False] * len(v)
            for vi, ri, h in zip(v, r, held):
                ax.plot(vi, ri, "o", ms=9, mfc="white" if h else col, mec=col, mew=2, zorder=3)
            vv = np.linspace(0, v.max() * 1.08, 50)
            if ft and "slope" in ft:
                ax.plot(vv, (ft["slope"] * vv + ft["intercept"]) * 1e3, color=col, lw=2, label="%s: board line" % calc.CARRIER_NAME[c])
            m = np.array([calc.model_rise(kit, port, c, x) for x in vv]) * 1e3
            if not far:
                ax.plot(vv, m, ls="--", color=col, lw=1.3, alpha=0.8, label="%s: MODEL" % calc.CARRIER_NAME[c])
            allv += list(v)
            allr += list(r)
            allm += list(m)
        ax.plot([], [], "o", mfc=style.INK2, mec=style.INK2, label="builds the line")
        ax.plot([], [], "o", mfc="white", mec=style.INK2, mew=2, label="held back to test it")
        if far:
            ax.text(0.015, 0.97, "MODEL not drawn: at the highest level it predicts about %.0f dB more than the board recorded.\n"
                    "Check the levels typed and the RF path (kit hint: a generator set in volts or for a high-impedance\n"
                    "load, or a loose cable, gives a response much weaker than designed)." % far,
                    transform=ax.transAxes, va="top", fontsize=8.8, color=style.INK,
                    bbox=dict(boxstyle="round,pad=0.5", fc="#fff4e5", ec=style.WARN))
        ax.set_xlabel("RF amplitude at %s (V peak)%s" % (port, "" if cfg.get("level_known_from") == "power meter" else ", from the generator setting"))
        ax.set_ylabel("rise of X above RF off (mV)")
        ax.set_title("The board's own straight line at each MRI frequency")
        ax.legend(loc="lower right", fontsize=8.5)
        ax.set_xlim(0, max(allv) * 1.1 if allv else 1)
        fig.tight_layout()

    # ---- panel 4: the check
    def _p4(self, an):
        fig = self.fig
        ax = fig.add_subplot(1, 1, 1)
        paired = an.get("paired")
        if not paired or not any(an["fits"]):
            ax.axis("off")
            ax.text(0.02, 0.6, "Needs the levels of this recording, with at least three steps per run.", fontsize=12, color=style.INK2)
            return
        verdicts = []
        xs, labels = [], []
        pos = 0
        for i, (pr, ft) in enumerate(zip(paired, an["fits"])):
            if not ft or "slope" not in ft:
                continue
            col = style.CARRIER_COLOUR.get(pr["carrier"], style.S1)
            for p, e, h in zip(pr["points"], ft["err_db"], ft["held"]):
                lim = 0.2 if p["v"] >= 0.3 else 1.0
                ax.add_patch(FancyBboxPatch((pos - 0.4, -lim), 0.8, 2 * lim, boxstyle="square,pad=0", fc="#e9f6ec", ec="none", zorder=0))
                ax.bar(pos, e, width=0.55, color="white" if h else col, edgecolor=col, lw=1.6, zorder=2)
                xs.append(pos)
                labels.append("%g dBm\n%.2f V" % (p["dbm"], p["v"]))
                pos += 1
            pr_rule = ft.get("pass_rule")
            verdicts.append("%s: %s" % (calc.CARRIER_NAME[pr["carrier"]], "no held-back point" if pr_rule is None else
                                         ("PASS - held-back points within the rule" if pr_rule else "FAIL - a held-back point is outside the rule")))
            pos += 0.8
        ax.axhline(0, color=style.AXIS, lw=1)
        ax.set_xticks(xs)
        ax.set_xticklabels(labels, fontsize=8)
        ax.set_ylabel("error against the line (dB)")
        self.fig.text(0.08, 0.965, "How far each point lies from the line. Hollow: held back (the test). Filled: built the line.",
                      va="top", fontsize=11, fontweight="bold", color=style.INK)
        self.fig.text(0.08, 0.905, "\n".join(verdicts), va="top", fontsize=10, color=style.INK)
        ax.set_xlabel("level at the port   (green band: the firmware's pass rule)")
        ax.grid(axis="x", visible=False)
        fig.subplots_adjust(left=0.08, right=0.98, top=0.78, bottom=0.12)

    # ---- panel 5: use it
    def _p5(self, an):
        fig = self.fig
        paired = an.get("paired")
        if not paired or not any(an["fits"]):
            ax = fig.add_subplot(1, 1, 1)
            ax.axis("off")
            ax.text(0.02, 0.6, "Needs the levels of this recording, with at least three steps per run.", fontsize=12, color=style.INK2)
            return
        rows = []
        for pr, ft in zip(paired, an["fits"]):
            if not ft or "slope" not in ft:
                continue
            for p, h in zip(pr["points"], ft["held"]):
                if h:
                    rep = (p["rise"] - ft["intercept"]) / ft["slope"]
                    rows.append((pr["carrier"], p, rep, 20 * np.log10(rep / p["v"]) if rep > 0 else float("nan")))
        if not rows:
            ax = fig.add_subplot(1, 1, 1)
            ax.axis("off")
            ax.text(0.02, 0.6, "No held-back level: a run needs five or more steps.", fontsize=12, color=style.INK2)
            return
        best = max(rows, key=lambda r: r[1]["v"])
        ax0 = fig.add_axes([0.03, 0.62, 0.94, 0.33])
        ax0.axis("off")
        car, p, rep, d = best
        for k, (lab, val) in enumerate((("applied at %s" % (an["cfg"] or {}).get("port", "the port"), "%.3f V" % p["v"]),
                                        ("the board reports", "%.3f V" % rep), ("difference", "%+.2f dB" % d))):
            ax0.text(0.02 + k * 0.33, 0.75, lab, fontsize=10, color=style.INK2)
            ax0.text(0.02 + k * 0.33, 0.25, val, fontsize=30, fontweight="bold",
                     color=style.INK if k < 2 else ("#006c10" if abs(d) <= (0.2 if p["v"] >= 0.3 else 1.0) else style.BAD))
        ax0.text(0.02, -0.12, "%s, %g dBm: a level the line did not use.\nBoth numbers rest on the same %s, so this shows that the conversion is consistent, not that the %s is right."
                 % (calc.CARRIER_NAME[car], p["dbm"], (an["cfg"] or {}).get("level_known_from", "source"),
                    "meter" if (an["cfg"] or {}).get("level_known_from") == "power meter" else "generator"), fontsize=9, color=style.INK2)
        ax = fig.add_axes([0.08, 0.08, 0.88, 0.45])
        for car, p, rep, d in rows:
            col = style.CARRIER_COLOUR.get(car, style.S1)
            ax.plot(p["v"], rep, "o", ms=9, color=col)
        mx = max(max(r[1]["v"], r[2]) for r in rows) * 1.1
        ax.plot([0, mx], [0, mx], color=style.AXIS, lw=1.2, ls="--")
        ax.text(mx * 0.98, mx * 0.9, "reported = applied", ha="right", fontsize=8.5, color=style.INK2)
        for car in sorted(set(r[0] for r in rows)):
            ax.plot([], [], "o", color=style.CARRIER_COLOUR.get(car, style.S1), label=calc.CARRIER_NAME[car])
        ax.legend(loc="upper left", fontsize=8.5)
        ax.set_xlim(0, mx)
        ax.set_ylim(0, mx)
        ax.set_xlabel("applied (V peak)")
        ax.set_ylabel("reported by the board (V peak)")
