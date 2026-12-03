"""Page 3: the memory-chip and microSD test of E7, run through the ST-LINK on the storage test firmware."""
import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from . import bench_req as br
from . import style
from .app import Page, figure
from .bench_controls import CONFIRM, can_request, is_recording
from .board_link import speeds

WRITE_LIMIT, RECORDER_RATE = 6.8, 3.4        # MB/s: pass limit of the kit (twice what the recorder writes)
RESULT = {0: "not run", 1: "PASS", 2: "WARN", 3: "FAIL"}
SD_STATE = {0: "no card", 1: "card present", 2: "mounted", 3: "error", 4: "safe to remove"}

CHECKS = ["Supply output was OFF when the card went into J601",
          "Bench supply 7.4 V, current limit 0.50 A",
          "No USB cable in the board",
          "Programming head held flat on J901, ground lead clipped",
          "The storage test firmware is on the board (screen dark is normal)"]
LAST_CHECK = {"storage": CHECKS[-1], "bench_req": "Nothing records now, and the card may get an 8 MiB test file"}
HEAD = {"storage": ("Memory chip and microSD card (E7)",
                    "The PC asks the storage test firmware for six tests through the ST-LINK and reads each "
                    "result: the 8 MiB buffer memory ten times in full, then the card's start-up, mount, and a "
                    "1 MiB write and read-back with its speed. Recording needs both."),
        "bench_req": ("Memory chip and microSD card (board self-test)",
                      "The board runs the measurement firmware 0.1.1-c1, so no other firmware is needed. The PC asks "
                      "it for its own self-test through the ST-LINK. Its card test writes 8 MiB in 64 KiB commands, "
                      "the same command size as the recorder, reads it back, checks it and deletes the file. The "
                      "buffer memory is tested in the same run.")}


class StoragePage(Page):
    title = "Memory and SD test"
    min_size = (1100, 640)

    def __init__(self, master, app):
        super().__init__(master, app)
        left = ttk.Frame(self, style="Card.TFrame", padding=14)
        left.pack(side="left", fill="y", padx=(0, 8))
        self.head = ttk.Label(left, text=HEAD["storage"][0], style="CardHead.TLabel")
        self.head.pack(anchor="w")
        self.intro = ttk.Label(left, style="CardMuted.TLabel", wraplength=430, justify="left", text=HEAD["storage"][1])
        self.intro.pack(anchor="w", pady=(2, 10))
        self.vars, self.check_btns = [], []
        for c in CHECKS:
            v = tk.BooleanVar(value=False)
            cb = ttk.Checkbutton(left, text=c, variable=v, command=self._enable)
            cb.pack(anchor="w", pady=1)
            self.vars.append(v)
            self.check_btns.append(cb)
        self._mode = "storage"
        self._shown_runs = None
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
        if self._mode == "bench_req":
            ok, _why = can_request(self.app, st)
            ready = all(v.get() for v in self.vars) and ok and not is_recording(st["bench"]) and st["bench"]["app_state"] == 0
            self.run_btn.configure(state="normal" if ready else "disabled")
            return
        ready = (all(v.get() for v in self.vars) and st and st.get("connected") and st.get("image") == "storage"
                 and not st.get("relaxed"))                # the kit's identity check must pass before any write
        busy = self.app.link is not None and self.app.link.job_progress is not None
        self.run_btn.configure(state="normal" if ready and not busy else "disabled")

    def _set_mode(self, mode):
        """storage: the kit's E7 on the storage test firmware; bench_req: the self-test of the 0.1.1-c1 firmware."""
        if mode == self._mode:
            return
        self._mode = mode
        self.head.configure(text=HEAD[mode][0])
        self.intro.configure(text=HEAD[mode][1])
        self.check_btns[-1].configure(text=LAST_CHECK[mode])
        self.vars[-1].set(False)
        self.run_btn.configure(text="Run the board's self-test (card and memory)" if mode == "bench_req" else "Run the memory and card test")
        self._kit_buttons_for = "changed"
        self._shown_runs = None

    def _kit_buttons(self):
        mode = "sim" if self.app.simulated else ("stlink" if self.app.link else None)
        if self._mode == "bench_req":
            mode = None                                  # this firmware tests the card itself: no other firmware needed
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
        if self._mode == "bench_req":
            if messagebox.askokcancel("Board request: self-test", CONFIRM[br.REQ_SELFTEST]):
                self.app.link.submit("bench_request", number=br.REQ_SELFTEST)
            return
        if not messagebox.askokcancel("Memory and card test", "Run the six storage tests now? It takes about 4 minutes; "
                                      "hold the head on J901 the whole time."):
            return
        self.app.link.submit("storage_test")

    # ------------------------------------------------------------------ display
    def on_show(self):
        self.on_tick()

    def on_tick(self):
        st, _ = self.app.live_state()
        self._set_mode("bench_req" if st and st.get("connected") and st.get("image") == "bench_req" and st.get("bench") else "storage")
        self._kit_buttons()
        link = self.app.link
        if self._mode == "bench_req":
            self._bench_tick(st)
            return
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
        if link is not None and link.job_result is not None and link.job_result.get("job") in ("storage_test", "sim_flash"):
            res = link.job_result
            link.job_result = None
            if res.get("ok") and "values" in res and "flashed" not in res["values"]:
                self._show_result(res["values"])
                self.prog_text.configure(text="Finished.")
            elif not res.get("ok"):
                self.prog_text.configure(text="Stopped: %s" % res.get("error"))
                messagebox.showwarning("Memory and card test", res.get("error"))
        self._enable()

    def _bench_tick(self, st):
        b = st["bench"]
        link = self.app.link
        self.fw.configure(text="%s runs: ready. Card: %s." % (st.get("bench_label"), br.SD_STATE.get(b["sd_state"], "?")))
        if link.job_progress is not None:
            self.prog["value"] = link.job_progress["fraction"]
            self.prog_text.configure(text=link.job_progress["text"])
        else:
            self.prog["value"] = 1.0 if b["st_runs"] else 0.0
            self.prog_text.configure(text=self.app.bench_msg or ("" if b["st_runs"] else "Not run since the board's last reset."))
        if b["st_runs"] != self._shown_runs:
            self._shown_runs = b["st_runs"]
            self._show_selftest(b)
        self._enable()

    def _show_selftest(self, b):
        """The self-test rows of the status block, card and memory first, with the card speed chart."""
        rows = {n: (r, det) for n, r, det in b["rows"]}
        self.tree.delete(*self.tree.get_children())
        fig = self.fig
        fig.clear()
        if not b["st_runs"] or not rows:
            self.tree.insert("", "end", text="No self-test from the PC since the board's last reset", values=("", ""))
            ax = fig.add_subplot(1, 1, 1)
            ax.axis("off")
            ax.text(0, 0.6, "Card write and read speed appear here after the self-test.", fontsize=10, color=style.INK2)
            self.canvas.draw_idle()
            return
        add = lambda k, v, j="": self.tree.insert("", "end", text=k, values=(v, j), tags=(j,) if j else ())
        word = lambda r: {0: "SKIP", 1: "PASS", 2: "WARN", 3: "FAIL"}.get(r, "?")
        add("Self-test run %d" % b["st_runs"], "%.1f s: %d PASS, %d WARN, %d FAIL" % (b["st_ms"] / 1000.0, b["st_pass"], b["st_warn"], b["st_fail"]))
        order = [n for n in ("SD", "PSRAM") if n in rows] + [n for n in rows if n not in ("SD", "PSRAM")]
        label = {"SD": "microSD card (8 MiB, 64 KiB commands)", "PSRAM": "Buffer memory chip (8 MiB)"}
        for n in order:
            r, det = rows[n]
            add(label.get(n, "   " + n), "%s  %s" % (word(r), det), word(r) if r in (1, 3) else "")
        w, rd = speeds(rows.get("SD", (0, ""))[1])
        ax = fig.add_subplot(1, 1, 1)
        if w is not None:
            self._speed_chart(ax, w, rd, "microSD card speed, board self-test")
        else:
            ax.axis("off")
            ax.text(0, 0.6, "The self-test gave no card speed: %s" % (rows.get("SD", (0, "no SD row"))[1] or "no detail"),
                    fontsize=10, color=style.INK2)
        fig.tight_layout()
        self.canvas.draw_idle()

    def _speed_chart(self, ax, w, r, title):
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
        ax.set_title(title + ("  (SIMULATED)" if self.app.simulated else ""), pad=22)
        ax.grid(axis="y", visible=False)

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
            self._speed_chart(ax, w, r, "microSD card speed")
        else:
            ax.axis("off")
        fig.tight_layout()
        self.canvas.draw_idle()
