"""Main window: data source bar, six pages, safety footer."""
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import APP_VERSION, style
from .board_link import LiveLink
from .kit import APP_DIR, ROOT_DIR
from .recording import Recording, find_recordings, size_text


class Page(ttk.Frame):
    title = "page"
    min_size = (1100, 640)          # below this window size the page scrolls

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app

    def on_recording(self):
        pass

    def on_tick(self):
        pass

    def on_show(self):
        pass


def figure(parent, w=8, h=5, toolbar=False):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
    fig = Figure(figsize=(w, h), dpi=96)
    canvas = FigureCanvasTkAgg(fig, master=parent)
    if toolbar:
        tb = NavigationToolbar2Tk(canvas, parent, pack_toolbar=False)
        tb.update()
        tb.pack(side="bottom", fill="x")
    canvas.get_tk_widget().pack(side="top", fill="both", expand=True)
    return fig, canvas


class App(tk.Tk):
    def __init__(self, kit, rec_path=None, mode="recording", cli=None):
        super().__init__()
        style.setup_matplotlib()
        self.kit, self.cli = kit, cli
        self.rec_path = rec_path
        self.rec, self.link = None, None
        self.bench_msg = ""                        # result of the last request to the measurement firmware
        self.pc_recordings = []                    # every recording folder found on this PC
        self.cache_dir = os.path.join(APP_DIR, "cache")
        self.data_dir = os.path.join(APP_DIR, "data")
        self.title("RFVD Rev A - demonstration (app %s)" % APP_VERSION)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry("%dx%d+10+10" % (min(1400, sw - 20), min(900, sh - 70)))
        self.minsize(700, 450)
        if sw < 1440 or sh < 960:                   # a laptop screen: use all of it
            try:
                self.state("zoomed")
            except tk.TclError:
                pass
        self.screen_scale = max(1.3, min(2.0, (sh - 290) / 320.0))
        self.configure(bg=style.PAGE)
        self.sens = tk.DoubleVar(value=25.0)       # step sensitivity in µV, shared by the Input and Calibration pages
        self._style()
        self._top_bar()
        self._footer()
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        from .page_screen import ScreenPage
        from .page_board import BoardPage
        from .page_storage import StoragePage
        from .page_input import InputPage
        from .page_cal import CalPage
        from .page_experiments import ExperimentsPage
        self.pages = []
        from .scroll import ScrollArea
        self.scroll_areas = []
        for cls in (ScreenPage, BoardPage, StoragePage, InputPage, CalPage, ExperimentsPage):
            w, h = cls.min_size(self) if callable(getattr(cls, "min_size", None)) else cls.min_size
            area = ScrollArea(self.nb, min_w=w, min_h=h)
            p = cls(area.body, self)
            p.pack(fill="both", expand=True)
            self.nb.add(area, text="  %s  " % cls.title)
            self.pages.append(p)
            self.scroll_areas.append(area)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.current_page().on_show())
        self.mode_var.set(mode)
        self.set_mode(mode)
        self.after(50, self.refresh_recordings)
        if rec_path:
            self.after(100, lambda: self.load_recording(rec_path))
        self.after(500, self._tick)
        self.protocol("WM_DELETE_WINDOW", self._close)

    # ------------------------------------------------------------------ layout
    def _style(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", font=style.UI_FONT, background=style.PAGE, foreground=style.INK)
        s.configure("TNotebook", background=style.PAGE, borderwidth=0)
        s.configure("TNotebook.Tab", font=style.UI_BOLD, padding=(10, 6))
        s.map("TNotebook.Tab", background=[("selected", style.SURFACE)])
        s.configure("TFrame", background=style.PAGE)
        s.configure("Card.TFrame", background=style.SURFACE, relief="flat")
        s.configure("Card.TLabel", background=style.SURFACE)
        s.configure("Muted.TLabel", foreground=style.INK2)
        s.configure("CardMuted.TLabel", background=style.SURFACE, foreground=style.INK2)
        s.configure("Head.TLabel", font=style.UI_BIG)
        s.configure("CardHead.TLabel", font=style.UI_BIG, background=style.SURFACE)
        s.configure("Big.TLabel", font=style.UI_HUGE, background=style.SURFACE)
        s.configure("Treeview", rowheight=24, font=style.UI_FONT)
        s.configure("Treeview.Heading", font=style.UI_BOLD)
        s.configure("Accent.TButton", font=style.UI_BOLD)

    def _top_bar(self):
        bar = ttk.Frame(self, padding=(10, 8))
        bar.pack(fill="x")
        self.top_bar = bar
        ttk.Label(bar, text="RFVD Rev A", font=("Segoe UI", 18, "bold")).pack(side="left")
        ttk.Label(bar, text="  RF voltage detector for implant leads in MRI", style="Muted.TLabel").pack(side="left")
        self.sim_badge = tk.Label(self, text="SIMULATED BOARD: rehearsal values from the kit's simulator, not measurements",
                                  bg=style.SIM, fg="white", font=("Segoe UI", 11, "bold"), pady=4)
        right = ttk.Frame(bar)
        right.pack(side="right")
        ttk.Label(right, text="Board data from:").pack(side="left", padx=(0, 6))
        self.mode_var = tk.StringVar(value="recording")
        for val, text in (("recording", "Recording only"), ("stlink", "Live board (ST-LINK)"), ("sim", "Simulated board (rehearsal)")):
            ttk.Radiobutton(right, text=text, value=val, variable=self.mode_var,
                            command=lambda: self.set_mode(self.mode_var.get())).pack(side="left", padx=4)
        self.link_label = ttk.Label(right, text="", style="Muted.TLabel", wraplength=250, justify="left")
        self.link_label.pack(side="left", padx=(10, 0))

    def _footer(self):
        bar = ttk.Frame(self, padding=(10, 4))
        bar.pack(fill="x", side="bottom")
        ttk.Label(bar, text="ST-LINK on J901 only  |  no USB cable in the board  |  bench supply 7.4 V, limit 0.50 A",
                  style="Muted.TLabel").pack(side="left")
        ttk.Button(bar, text="Open recording...", command=self.ask_recording).pack(side="right")
        self.rec_pick = ttk.Combobox(bar, state="readonly", width=30)
        self.rec_pick.pack(side="right", padx=(4, 6))
        self.rec_pick.bind("<<ComboboxSelected>>", self._picked)
        ttk.Label(bar, text="Recordings on this PC:", style="Muted.TLabel").pack(side="right")
        self.rec_label = ttk.Label(bar, text="No recording loaded", style="Muted.TLabel")
        self.rec_label.pack(side="right", padx=10)
        self.progress = ttk.Progressbar(bar, length=160, mode="determinate", maximum=1.0)

    # ------------------------------------------------------------------ data sources
    def set_mode(self, mode):
        if self.link is not None:
            self.link.stop()
            self.link = None
        if mode == "sim":
            self.sim_badge.pack(fill="x", after=self.top_bar)
        else:
            self.sim_badge.pack_forget()
        if mode in ("stlink", "sim"):
            try:
                self.link = LiveLink(self.kit, mode, cli=self.cli)
                self.link.start()
            except Exception as e:
                messagebox.showerror("Board link", str(e))
                self.mode_var.set("recording")
                self.link = None
        for p in self.pages:
            p.on_tick()

    @property
    def simulated(self):
        return self.link is not None and self.link.simulated

    def live_state(self):
        if self.link is None:
            return None, []
        return self.link.snapshot_state()

    def recording_roots(self):
        roots = [os.path.join(APP_DIR, "recordings"), os.path.join(ROOT_DIR, "RawData"), os.path.join(ROOT_DIR, "RFVData")]
        if self.rec is not None:
            roots.append(os.path.dirname(self.rec.path))
            roots.append(self.rec.path)
        return roots

    def refresh_recordings(self):
        try:
            self.pc_recordings = find_recordings(self.recording_roots(), self.kit)
        except Exception:
            self.pc_recordings = []
        self.rec_pick.configure(values=["%s  (%s)" % (r["name"], size_text(r["bytes"])) for r in self.pc_recordings])
        if self.rec is not None:
            for i, r in enumerate(self.pc_recordings):
                if os.path.realpath(r["path"]) == os.path.realpath(self.rec.path):
                    self.rec_pick.current(i)
        elif not self.pc_recordings:
            self.rec_pick.set("none found")

    def _picked(self, _e=None):
        i = self.rec_pick.current()
        if 0 <= i < len(self.pc_recordings):
            p = self.pc_recordings[i]["path"]
            if self.rec is None or os.path.realpath(p) != os.path.realpath(self.rec.path):
                self.load_recording(p)

    def ask_recording(self):
        start = os.path.dirname(self.rec.path) if self.rec else os.path.dirname(APP_DIR)
        d = filedialog.askdirectory(title="Folder of one recording (it holds SEG0000.RFV ...)", initialdir=start)
        if d:
            self.load_recording(d)

    def load_recording(self, path):
        try:
            rec = Recording(self.kit, path, self.cache_dir)
        except Exception as e:
            messagebox.showerror("Recording", str(e))
            return
        self.rec_label.configure(text="Reading %s (%s) ..." % (os.path.basename(path), size_text(rec.size_bytes)))
        self.progress.pack(side="right")
        self.progress["value"] = 0
        box = {}

        def work():
            try:
                rec.load(progress=lambda f: box.__setitem__("f", f))
                box["done"] = rec
            except Exception as e:
                box["error"] = e

        threading.Thread(target=work, daemon=True).start()

        def poll():
            if "f" in box:
                self.progress["value"] = box["f"]
            if "error" in box:
                self.progress.pack_forget()
                self.rec_label.configure(text="Could not read the recording")
                messagebox.showerror("Recording", str(box["error"]))
                return
            if "done" in box:
                self.progress.pack_forget()
                self.rec = box["done"]
                self.rec_label.configure(text="Recording %s  |  %s  |  %s" % (self.rec.name, self.rec.carrier_text, size_text(self.rec.size_bytes)))
                self.refresh_recordings()
                for p in self.pages:
                    p.on_recording()
                return
            self.after(200, poll)

        poll()

    # ------------------------------------------------------------------ periodic
    def current_page(self):
        return self.pages[self.nb.index(self.nb.select())]

    def _tick(self):
        st, _ = self.live_state()
        if self.link is None:
            self.link_label.configure(text="")
        elif st and st.get("connected"):
            img = st.get("image")
            if img == "bench_req":
                text = "Connected: %s, live status block" % (st.get("bench_label") or "measurement firmware")
            elif img == "not in the kit":
                text = "Connected: firmware not in the kit (log only)"
            elif st.get("relaxed"):
                text = "Connected: %s firmware, READ ONLY (identity check failed, see Board and temperature)" % img
            else:
                text = "Connected: %s firmware" % img
            self.link_label.configure(text=text)
        elif st and st.get("error"):
            self.link_label.configure(text="Not connected: %s (see Board and temperature)" % st["error"])
        else:
            self.link_label.configure(text="Connecting ...")
        res = self.link.job_result if self.link is not None else None
        if res is not None and res.get("job") == "bench_request":
            from .bench_controls import result_message
            self.link.job_result = None
            text, problem = result_message(res)
            self.bench_msg = text
            if problem:
                from tkinter import messagebox
                self.after(10, lambda: messagebox.showwarning("Board request", text))
        try:
            self.current_page().on_tick()
        except Exception as e:                     # a page must never stop the timer
            self.link_label.configure(text="Display error: %s" % str(e)[:60])
        self.after(700, self._tick)

    def _close(self):
        if self.link is not None:
            self.link.stop()
        self.destroy()
