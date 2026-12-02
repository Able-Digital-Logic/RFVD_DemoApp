"""Page 3: the memory-chip and microSD test of E7, run through the ST-LINK on the storage test firmware."""
import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from . import style
from .app import Page, figure

WRITE_LIMIT, RECORDER_RATE = 6.8, 3.4        # MB/s: pass limit of the kit (twice what the recorder writes)
RESULT = {0: "not run", 1: "PASS", 2: "WARN", 3: "FAIL"}
SD_STATE = {0: "no card", 1: "card present", 2: "mounted", 3: "error", 4: "safe to remove"}

CHECKS = ["Supply output was OFF when the card went into J601",
          "Bench supply 7.4 V, current limit 0.50 A",
          "No USB cable in the board",
          "Programming head held flat on J901, ground lead clipped",
          "The storage test firmware is on the board (screen dark is normal)"]


class StoragePage(Page):
    title = "Memory and SD test"
    min_size = (1100, 640)

    def __init__(self, master, app):
        super().__init__(master, app)
        left = ttk.Frame(self, style="Card.TFrame", padding=14)
        left.pack(side="left", fill="y", padx=(0, 8))
        ttk.Label(left, text="Memory chip and microSD card (E7)", style="CardHead.TLabel").pack(anchor="w")
        ttk.Label(left, style="CardMuted.TLabel", wraplength=430, justify="left",
                  text="The PC asks the storage test firmware for six tests through the ST-LINK and reads each "
                       "result: the 8 MiB buffer memory ten times in full, then the card's start-up, mount, and a "
                       "1 MiB write and read-back with its speed. Recording needs both.").pack(anchor="w", pady=(2, 10))
        self.vars = []
        for c in CHECKS:
            v = tk.BooleanVar(value=False)
            ttk.Checkbutton(left, text=c, variable=v, command=self._enable).pack(anchor="w", pady=1)
            self.vars.append(v)
        self.fw = ttk.Label(left, text="", style="Card.TLabel", font=style.UI_BOLD, wraplength=430, justify="left")
        self.fw.pack(anchor="w", pady=(12, 4))
        self.run_btn = ttk.Button(left, text="Run the memory and card test", style="Accent.TButton", command=self._run)
        self.run_btn.pack(anchor="w", pady=4, fill="x")
        self.kit_btns = ttk.Frame(left, style="Card.TFrame")
        self.kit_btns.pack(fill="x", pady=(6, 0))
        self.prog = ttk.Progressbar(left, maximum=1.0, length=400)
        self.prog.pack(fill="x", pady=(14, 2))
        self.prog_text = ttk.Label(left, text="", style="CardMuted.TLabel")
        self.prog_text.pack(anchor="w")
        ttk.Label(left, style="CardMuted.TLabel", wraplength=430, justify="left",
                  text="Firmware is loaded with the kit's own program, which checks the file before it flashes. "
                       "This app never flashes a real board.").pack(anchor="w", pady=(16, 0))

        right = ttk.Frame(self, style="Card.TFrame", padding=14)
        right.pack(side="left", fill="both", expand=True)
        from .scroll import scrolled_tree
        tf, self.tree = scrolled_tree(right, columns=("v", "j"), show="tree headings", height=9)
        for c, t, w in (("#0", "Result", 260), ("v", "Value", 300), ("j", "", 70)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c != "j" else "center")
        self.tree.tag_configure("FAIL", foreground=style.BAD)
        self.tree.tag_configure("PASS", foreground="#006c10")
        tf.pack(fill="x")
        self.fig, self.canvas = figure(right, 7, 3)
        self._kit_buttons_for = None
        self._show_result(None)

    # ------------------------------------------------------------------ state
    def _enable(self):
        st, _ = self.app.live_state()
        ready = all(v.get() for v in self.vars) and st and st.get("connected") and st.get("image") == "storage"
        busy = self.app.link is not None and self.app.link.job_progress is not None
        self.run_btn.configure(state="normal" if ready and not busy else "disabled")

    def _kit_buttons(self):
        mode = "sim" if self.app.simulated else ("stlink" if self.app.link else None)
        if mode == self._kit_buttons_for:
            return
        self._kit_buttons_for = mode
        for w in self.kit_btns.winfo_children():
            w.destroy()
        if mode == "sim":
            ttk.Button(self.kit_btns, text="Simulated: load the storage test firmware",
                       command=lambda: self.app.link.submit("sim_flash", image="storage")).pack(fill="x", pady=1)
            ttk.Button(self.kit_btns, text="Simulated: put the bench firmware back",
                       command=lambda: self.app.link.submit("sim_flash", image="bench")).pack(fill="x", pady=1)
        elif mode == "stlink":
            ttk.Button(self.kit_btns, text="Kit terminal: load the storage test firmware",
                       command=lambda: self._kit_terminal("flash storage")).pack(fill="x", pady=1)
            ttk.Button(self.kit_btns, text="Kit terminal: put the bench firmware back",
                       command=lambda: self._kit_terminal("flash bench")).pack(fill="x", pady=1)

    def _kit_terminal(self, args):
        tools = self.app.kit.tools
        if not messagebox.askokcancel("Kit program", "This opens a terminal with the kit's program:\n\n  py rfvd_lab.py %s\n\n"
                                      "The kit checks the file and asks before it flashes. Close this app's live link "
                                      "first? The programmer can serve only one program at a time." % args):
            return
        self.app.mode_var.set("recording")
        self.app.set_mode("recording")
        if sys.platform.startswith("win"):
            subprocess.Popen(["cmd", "/k", "py", "rfvd_lab.py"] + args.split(), cwd=tools, creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            messagebox.showinfo("Kit program", "Run in a terminal, in %s:\n\npy rfvd_lab.py %s" % (tools, args))

    def _run(self):
        if not messagebox.askokcancel("Memory and card test", "Run the six storage tests now? It takes about 4 minutes; "
                                      "hold the head on J901 the whole time."):
            return
        self.app.link.submit("storage_test")

    # ------------------------------------------------------------------ display
    def on_show(self):
        self.on_tick()

    def on_tick(self):
        self._kit_buttons()
        st, _ = self.app.live_state()
        link = self.app.link
        if link is None:
            self.fw.configure(text="Choose Live board (or Simulated board) at the top to run this test.")
        elif st and st.get("connected"):
            img = st.get("image")
            self.fw.configure(text={"storage": "Storage test firmware runs: ready.",
                                    "bench": "Bench firmware runs: load the storage test firmware first.",
                                    "measure": "Measurement firmware runs: load the storage test firmware first."}.get(img, img))
        else:
            self.fw.configure(text="Board not connected: %s" % ((st or {}).get("error") or "connecting"))
        if link is not None and link.job_progress:
            self.prog["value"] = link.job_progress["fraction"]
            self.prog_text.configure(text=link.job_progress["text"])
        if link is not None and link.job_result is not None:
            res = link.job_result
            link.job_result = None
            if res.get("ok") and "values" in res and "flashed" not in res["values"]:
                self._show_result(res["values"])
                self.prog_text.configure(text="Finished.")
            elif not res.get("ok"):
                self.prog_text.configure(text="Stopped: %s" % res.get("error"))
                messagebox.showwarning("Memory and card test", res.get("error"))
        self._enable()

    def _show_result(self, o):
        self.tree.delete(*self.tree.get_children())
        fig = self.fig
        fig.clear()
        if not o:
            self.tree.insert("", "end", text="No test run yet", values=("", ""))
            ax = fig.add_subplot(1, 1, 1)
            ax.axis("off")
            ax.text(0, 0.6, "Card write speed appears here after the test.", fontsize=10, color=style.INK2)
            self.canvas.draw_idle()
            return
        add = lambda k, v, j="": self.tree.insert("", "end", text=k, values=(v, j), tags=(j,) if j else ())
        add("Memory chip identity", o.get("ps_id"), "PASS" if o.get("ps_init") == 0 else "FAIL")
        add("Quick test", RESULT.get(o.get("ps_quick"), "?"), RESULT.get(o.get("ps_quick"), ""))
        add("Full 8 MiB tests passed", "%d of 10" % o.get("ps_full_pass", 0), "PASS" if o.get("ps_full_pass") == 10 else "FAIL")
        add("Longest memory access", "%s µs" % o.get("ps_burst_us"), "")
        add("Card", SD_STATE.get(o.get("sd_state"), "?"), "PASS" if o.get("sd_state") == 2 else "FAIL")
        add("Card size / free", "%s GB / %s GB" % (o.get("sd_gb"), o.get("sd_free_gb")), "")
        if "sd_test" in o:
            add("Card write and read test", "%s  (%s)" % (RESULT.get(o["sd_test"], "?"), o.get("sd_text")), RESULT.get(o["sd_test"], ""))
        w, r = o.get("sd_write"), o.get("sd_read")
        ax = fig.add_subplot(1, 1, 1)
        if w is not None:
            names = ["write", "read"] if r is not None else ["write"]
            vals = [w, r] if r is not None else [w]
            ax.set_axisbelow(True)
            ax.barh(names, vals, color=style.S1, height=0.32, zorder=3)
            for i, val in enumerate(vals):
                ax.text(val, i, "  %.1f MB/s" % val, va="center", fontsize=9.5, fontweight="bold")
            tr = ax.get_xaxis_transform()
            ax.axvline(WRITE_LIMIT, color=style.INK, lw=1.2, ls="--", zorder=4)
            ax.text(WRITE_LIMIT, 1.02, "pass limit %.1f" % WRITE_LIMIT, transform=tr, ha="center", fontsize=8.5)
            ax.axvline(RECORDER_RATE, color=style.INK2, lw=1, ls=":", zorder=4)
            ax.text(RECORDER_RATE, 1.02, "recorder writes %.1f" % RECORDER_RATE, transform=tr, ha="center", fontsize=8.5, color=style.INK2)
            ax.set_xlim(0, max(vals + [WRITE_LIMIT]) * 1.35)
            ax.set_xlabel("MB/s")
            ax.set_title("microSD card speed" + ("  (SIMULATED)" if self.app.simulated else ""), pad=22)
            ax.grid(axis="y", visible=False)
        else:
            ax.axis("off")
        fig.tight_layout()
        self.canvas.draw_idle()
