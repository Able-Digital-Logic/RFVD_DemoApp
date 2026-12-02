"""Page 4: the detector signal of a recording, its events and temperatures, and what the reader checked."""
import tkinter as tk
from tkinter import ttk

import numpy as np

from . import style
from .app import Page, figure
from .recording import fmt_seconds


class InputPage(Page):
    title = "Input"
    min_size = (1150, 720)

    def __init__(self, master, app):
        super().__init__(master, app)
        left = ttk.Frame(self, style="Card.TFrame", padding=12)
        left.pack(side="left", fill="y", padx=(0, 8))
        ttk.Label(left, text="Recording", style="CardHead.TLabel").pack(anchor="w")
        self.name = ttk.Label(left, text="none loaded", style="CardMuted.TLabel", wraplength=330, justify="left")
        self.name.pack(anchor="w", pady=(0, 8))
        from .scroll import scrolled_tree
        tf, self.tree = scrolled_tree(left, columns=("v",), show="tree headings", height=12)
        self.tree.heading("#0", text="Check")
        self.tree.heading("v", text="Result")
        self.tree.column("#0", width=185)
        self.tree.column("v", width=185)
        self.tree.tag_configure("bad", foreground=style.BAD)
        self.tree.tag_configure("good", foreground="#006c10")
        tf.pack(fill="both", expand=True)
        opts = ttk.Frame(left, style="Card.TFrame")
        opts.pack(fill="x", pady=(10, 0))
        self.band = tk.BooleanVar(value=True)
        self.steps = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Show the lowest and highest sample of each 10 ms", variable=self.band, command=self.redraw).pack(anchor="w")
        ttk.Checkbutton(opts, text="Show the level steps found", variable=self.steps, command=self.redraw).pack(anchor="w")
        ttk.Button(opts, text="Show 200 raw samples", command=self._raw).pack(anchor="w", pady=(8, 0))
        self.note = ttk.Label(left, text="", style="CardMuted.TLabel", wraplength=340, justify="left")
        self.note.pack(anchor="w", pady=(10, 0))

        right = ttk.Frame(self, style="Card.TFrame", padding=8)
        right.pack(side="left", fill="both", expand=True)
        self.fig, self.canvas = figure(right, 9, 6, toolbar=True)
        self.mode = "trace"
        self.redraw()                      # without a recording: the prompt to open one

    def on_recording(self):
        self.mode = "trace"
        self._summary()
        self.redraw()

    # ------------------------------------------------------------------ summary
    def _summary(self):
        rec = self.app.rec
        self.tree.delete(*self.tree.get_children())
        if rec is None:
            return
        chk, nz = rec.check, rec.noise or {}
        self.name.configure(text="%s  |  %s\nboard %s  |  fw %s" % (rec.name, rec.carrier_text, rec.meta.get("board_uid"), rec.meta.get("fw_version")))
        add = lambda k, v, tag="": self.tree.insert("", "end", text=k, values=(v,), tags=(tag,) if tag else ())
        add("Length", fmt_seconds(chk["seconds"]) + " (%.1f s)" % chk["seconds"])
        add("Samples", "{:,}".format(chk["samples"]))
        add("Sample rate", "%.1f kS/s" % (rec.fs / 1e3))
        add("Damaged blocks", str(len(chk["block_problems"])), "good" if not chk["block_problems"] else "bad")
        add("Gaps in the samples", str(chk["gaps"]), "good" if not chk["gaps"] else "bad")
        add("Samples missing", str(chk["missing_samples"]), "good" if not chk["missing_samples"] else "bad")
        add("Firmware fault flags", ", ".join("%s %d" % kv for kv in chk["flag_blocks"].items()) or "none",
            "good" if not chk["flag_blocks"] else "bad")
        add("Ended with a stop mark", "yes" if chk["ended_with_stop"] else "no", "good" if chk["ended_with_stop"] else "bad")
        add("MARK presses", str(chk["marks"]))
        add("Detector reference (EREF)", "%.3f V (1.0 to 1.2 V)" % rec.eref_v, "good" if 1.0 <= rec.eref_v <= 1.2 else "bad")
        add("X with RF off (first 3 s)", "%.2f mV (within 50 mV)" % rec.zero_mv(), "good" if abs(rec.zero_mv()) <= 50 else "bad")
        if nz:
            lo, hi = nz["model_band_uv"]
            add("Noise of one sample", "%.0f µV (model %.0f-%.0f)" % (nz["std_uv"], lo, hi), "bad" if nz["std_uv"] > nz["investigate_uv"] else "")
            add("Even/odd sample offset", "%+.0f µV" % nz["offset_uv"], "bad" if abs(nz["offset_uv"]) > 100 else "")
            add("Noise without that offset", "%.0f µV" % nz["std_wo_offset_uv"], "good" if nz["std_wo_offset_uv"] <= hi * 1.1 else "")
            self.note.configure(text="Alternate samples differ by a steady %.0f µV (a tone at half the sample rate). "
                                     "With that offset removed, the noise is %.0f µV: inside the model band. The offset "
                                     "cancels in every mean, so the level readings do not move." % (abs(nz["offset_uv"]), nz["std_wo_offset_uv"])
                                if abs(nz.get("offset_uv", 0)) > 100 else "")

    # ------------------------------------------------------------------ plots
    def redraw(self):
        rec = self.app.rec
        fig = self.fig
        fig.clear()
        if rec is None:
            ax = fig.add_subplot(1, 1, 1)
            ax.axis("off")
            ax.text(0.02, 0.6, "Open a recording (button at the bottom right).", fontsize=12, color=style.INK2)
            self.canvas.draw_idle()
            return
        if self.mode == "raw":
            return self._draw_raw(rec)
        gs = fig.add_gridspec(2, 1, height_ratios=[3, 1.2], hspace=0.28)
        ax = fig.add_subplot(gs[0])
        t, x = rec.t, rec.x * 1e3
        if self.band.get():
            ax.fill_between(t, rec.xlo * 1e3, rec.xhi * 1e3, color="#e4e4e4", lw=0, label="lowest to highest sample (10 ms)")
        ax.plot(t, x, color="#5c5c5c", lw=1.0, label="X = VENV - EREF, mean of 10 ms")
        if self.steps.get():
            st = rec.steps(self.app.sens.get())
            for i, run in enumerate(st["runs"]):
                col = (style.S1, style.S2, style.S3)[i % 3]
                ax.plot([], [], color=col, lw=3, label="run %d: steps found (rise in mV)" % (i + 1))
                for p in run:
                    ax.hlines(p["mean"] * 1e3, p["t0"], p["t1"], color=col, lw=3)
                    ax.annotate("%+.3f" % (p["rise"] * 1e3), ((p["t0"] + p["t1"]) / 2, p["mean"] * 1e3), xytext=(0, 6),
                                textcoords="offset points", ha="center", fontsize=7.5, color=style.INK)
        for e in rec.events:
            if e["name"] == "MARK":
                ax.axvline(e["t"], color=style.INK, lw=1, ls=":")
                ax.text(e["t"], ax.get_ylim()[1], " MARK", fontsize=8, va="top")
        if self.band.get():
            lo, hi = np.percentile(rec.xlo * 1e3, 0.5), np.percentile(rec.xhi * 1e3, 99.5)
            ax.set_ylim(lo - 0.1 * (hi - lo), hi + 0.1 * (hi - lo))
        ax.set_ylabel("mV")
        ax.set_title("Detector output as the board recorded it  (%s, %s)" % (rec.name, rec.carrier_text))
        ax.legend(loc="upper left", fontsize=8)
        ax.set_xlim(t[0], t[-1])
        hk = rec.hk_series()
        ax2 = fig.add_subplot(gs[1], sharex=ax)
        if hk:
            ax2.plot(hk["t"], hk["tmp117_c"], color=style.S1, label="board")
            ax2.plot(hk["t"], hk["sht40_c"], color=style.S2, label="air")
            ax2.plot(hk["t"], hk["mcu_c"], color=style.S3, label="processor die")
            ax2.legend(loc="upper left", ncol=3, fontsize=8)
        ax2.set_ylabel("°C")
        ax2.set_xlabel("seconds from the start of the recording")
        fig.subplots_adjust(left=0.07, right=0.98, top=0.94, bottom=0.09)
        self.canvas.draw_idle()

    def _raw(self):
        self.mode = "raw" if self.mode == "trace" else "trace"
        self.redraw()

    def _draw_raw(self, rec):
        fig = self.fig
        ax = fig.add_subplot(1, 1, 1)
        v = np.asarray(rec.raw_example) * 1e3
        n = np.arange(len(v))
        ax.plot(n, v, color=style.INK2, lw=0.8)
        ax.plot(n[0::2], v[0::2], "o", color=style.S1, ms=4, label="even samples")
        ax.plot(n[1::2], v[1::2], "o", color=style.S2, ms=4, label="odd samples")
        if len(v) > 2:
            ax.axhline(v[0::2].mean(), color=style.S1, lw=1, ls="--")
            ax.axhline(v[1::2].mean(), color=style.S2, lw=1, ls="--")
        ax.set_xlabel("sample number (1.35 µs apart)")
        ax.set_ylabel("mV")
        ax.set_title("200 consecutive samples with RF off: the even and odd samples sit at two levels")
        ax.legend(loc="upper right")
        fig.tight_layout()
        self.canvas.draw_idle()

    def on_show(self):
        pass
