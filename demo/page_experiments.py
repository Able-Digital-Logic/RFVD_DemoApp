"""Page 6: the experiments of the bring-up kit, what each one proves, and how the demonstration uses it."""
import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from . import style
from .app import Page

# id, title, what it proves (from the cards), how the demonstration uses it, app page
EXPERIMENTS = [
    ("E0", "PC and programming head", "The PC, its programs and the self-built programming head are right.", "Slide: method", ""),
    ("E1", "Look and measure, no power", "No short circuits before the board is powered.", "Photo", ""),
    ("E2", "Harness and first power", "Supply current against voltage stays inside the model limit.", "Slide: first power", ""),
    ("E3", "Supply rails", "Each supply rail is inside its design window.", "Slide", ""),
    ("E4", "Display and bench firmware", "A running processor. Needs the display, which was not ordered.", "Not shown (no display)", ""),
    ("E5", "Screen, buttons, sensors", "Display, touch, buttons, temperature sensors, charger chip. Needs the display.", "Emulated screen instead", "Screen"),
    ("E6", "The PC reads the board", "Clock, crystal, sensors and serial number, read through the ST-LINK without changing anything.", "LIVE", "Board and temperature"),
    ("E7", "Memory and microSD", "The 8 MiB buffer memory passes ten full tests; the card writes fast enough to record.", "LIVE", "Memory and SD test"),
    ("E8", "Fit detector and adapters", "The hand-soldered detector U702 and the RF corner have the designed resistances.", "Photo", ""),
    ("E9", "Detector with a meter", "The detector answers a known RF level, read with a meter: the core function.", "Live with a generator, or slide", "Calibration"),
    ("E10", "Measurement firmware", "The ADC passes its self-test; the recording firmware runs.", "Self-test rows on the emulated screen", "Screen"),
    ("E11", "First recording", "A recording read back on the PC with no samples lost; noise against the model.", "Recorded", "Input"),
    ("E12", "Level steps on J701", "The response of the whole chain at both MRI frequencies.", "Recorded", "Calibration"),
    ("E13", "Calibrate through J702", "The board's own line at the probe port, and K between the ports.", "Recorded", "Calibration"),
    ("E14", "First calibrated measurement", "The board reports volts at the probe port.", "Recorded", "Calibration"),
]


class ExperimentsPage(Page):
    title = "Experiments"
    min_size = (1000, 560)

    def __init__(self, master, app):
        super().__init__(master, app)
        left = ttk.Frame(self, style="Card.TFrame", padding=12)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        ttk.Label(left, text="Bring-up experiments E0 to E14", style="CardHead.TLabel").pack(anchor="w")
        ttk.Label(left, text="Each stage starts only when the one before it has passed. The kit's program enforces the order.",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(2, 8))
        from .scroll import scrolled_tree
        tf, self.tree = scrolled_tree(left, columns=("t", "d", "p"), show="tree headings", height=12)
        for c, t, w in (("#0", "", 50), ("t", "Experiment", 230), ("d", "In the demonstration", 230), ("p", "App page", 170)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.tag_configure("live", foreground="#006c10")
        for e in EXPERIMENTS:
            self.tree.insert("", "end", iid=e[0], text=e[0], values=(e[1], e[3], e[4]), tags=("live",) if e[3] == "LIVE" else ())
        tf.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._select)

        right = ttk.Frame(self, style="Card.TFrame", padding=14)
        right.pack(side="left", fill="y")
        self.h = ttk.Label(right, text="", style="CardHead.TLabel", wraplength=380)
        self.h.pack(anchor="w")
        self.d = ttk.Label(right, text="Choose an experiment.", style="Card.TLabel", wraplength=380, justify="left")
        self.d.pack(anchor="w", pady=(6, 14))
        ttk.Button(right, text="Open its card (PDF)", command=self._card).pack(fill="x", pady=2)
        ttk.Button(right, text="Go to its page in this app", command=self._goto).pack(fill="x", pady=2)
        ttk.Button(right, text="Kit terminal: where the board stands", command=self._status).pack(fill="x", pady=(14, 2))
        ttk.Label(right, style="CardMuted.TLabel", wraplength=380, justify="left",
                  text="The stages: prepare (E0), board alive (E1-E6), memory and card (E7), RF input at rest (E8-E9), "
                       "digitised signal (E10-E12), calibration (E13-E14).").pack(anchor="w", pady=(18, 0))
        self.sel = None

    def _select(self, _e=None):
        s = self.tree.selection()
        if not s:
            return
        self.sel = next(e for e in EXPERIMENTS if e[0] == s[0])
        self.h.configure(text="%s  %s" % (self.sel[0], self.sel[1]))
        self.d.configure(text="%s\n\nIn the demonstration: %s." % (self.sel[2], self.sel[3]))

    def _card(self):
        if not self.sel:
            return
        p = self.app.kit.card_pdf(self.sel[0])
        if not p:
            messagebox.showinfo("Card", "No card file found for %s in %s" % (self.sel[0], self.app.kit.experiments_dir))
            return
        open_file(p)

    def _goto(self):
        if not self.sel or not self.sel[4]:
            return
        for i, p in enumerate(self.app.pages):
            if p.title == self.sel[4]:
                self.app.nb.select(i)

    def _status(self):
        tools = self.app.kit.tools
        if sys.platform.startswith("win"):
            subprocess.Popen(["cmd", "/k", "py", "rfvd_lab.py"], cwd=tools, creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            messagebox.showinfo("Kit program", "Run in a terminal, in %s:\n\npy rfvd_lab.py" % tools)


def open_file(path):
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
