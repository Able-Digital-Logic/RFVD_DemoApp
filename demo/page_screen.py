"""Page 1: the emulated board screen."""
import tkinter as tk
from tkinter import ttk

from . import style
from .app import Page
from .bench_controls import BenchControls
from .board_link import screen_events, screen_state_from_log
from .screen import EmulatedScreen
from .screendata import merged


class ScreenPage(Page):
    title = "Screen"

    @staticmethod
    def min_size(app):
        return 1050, int(320 * app.screen_scale) + 110

    def __init__(self, master, app):
        super().__init__(master, app)
        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=(10, 20), pady=6)
        self.screen = EmulatedScreen(left, scale=app.screen_scale, on_message=self._message)
        self.screen.pack()
        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=8)
        for text, what in (("MARK", "mark"), ("RECORD", "record"), ("Hold MARK", "mark_hold"), ("Hold RECORD", "record_long"),
                           ("Hold REC+MARK", "both_hold")):
            ttk.Button(btns, text=text, command=lambda w=what: self.screen.press(w)).pack(side="left", padx=2, expand=True, fill="x")
        app.bind("<KeyPress-m>", lambda e: self._key("mark"))
        app.bind("<KeyPress-r>", lambda e: self._key("record"))
        app.bind("<Escape>", lambda e: self._key("mark_hold"))
        app.bind("<KeyPress-s>", lambda e: self._key("both_hold"))
        app.bind("<KeyPress-l>", lambda e: self._key("record_long"))

        right = ttk.Frame(self, style="Card.TFrame", padding=16)
        right.pack(side="left", fill="both", expand=True, pady=6)
        ttk.Label(right, text="Emulated screen", style="CardHead.TLabel").pack(anchor="w")
        ttk.Label(right, style="Card.TLabel", wraplength=560, justify="left",
                  text="The school did not order the display, so this is a PC copy of the board's screens. "
                       "Its menus follow the firmware's own state machine and layouts, and it shows values read "
                       "from the board through the ST-LINK, or from a recording. Carrier and scanner mode changed "
                       "here change only this copy: it does not press buttons on the board.").pack(anchor="w", pady=(4, 12))
        self.src = ttk.Label(right, text="", style="Card.TLabel", font=style.UI_BOLD)
        self.src.pack(anchor="w")
        holder = ttk.Frame(right, style="Card.TFrame")
        holder.pack(fill="x", pady=4)
        self.msg = tk.Label(holder, text="", bg="#fff4e5", fg=style.INK, wraplength=540, justify="left", font=style.UI_FONT, padx=10, pady=8)
        ttk.Label(right, text="Keys: M = MARK, R = RECORD, Esc = hold MARK (back), L = hold RECORD, S = hold REC+MARK",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(10, 0))
        self.controls_holder = ttk.Frame(right, style="Card.TFrame")
        self.controls_holder.pack(fill="x")
        self.controls = BenchControls(self.controls_holder, app)
        ttk.Label(right, text="Newest screen and recording lines of the firmware log", style="Card.TLabel",
                  font=style.UI_BOLD).pack(anchor="w", pady=(18, 4))
        from .scroll import scrolled_listbox
        ef, self.events = scrolled_listbox(right, height=8, font=("Consolas", 10), relief="flat", bg="#fafafa")
        ef.pack(fill="x")
        self.ev_note = ttk.Label(right, text="", style="CardMuted.TLabel", wraplength=540, justify="left")
        self.ev_note.pack(anchor="w", pady=4)
        self._last = None

    def _key(self, what):
        if self.app.current_page() is self:
            self.screen.press(what)

    def _message(self, text):
        self.msg.configure(text=text)
        self.msg.pack(anchor="w", fill="x")
        if getattr(self, "_hide", None):
            self.after_cancel(self._hide)
        self._hide = self.after(12000, self.msg.pack_forget)

    def on_recording(self):
        self.on_tick()

    def on_tick(self):
        st, _ = self.app.live_state()
        d = merged(self.app.rec, st, self.app.kit, screen_state=screen_state_from_log, past=self.app.pc_recordings)
        if self.app.simulated:
            d["source"] = "SIMULATED board (rehearsal)"
        key = repr(sorted((k, str(v)) for k, v in d.items()))
        if key != self._last:
            self._last = key
            self.screen.set_data(d)
        self.src.configure(text="Values from: " + (d.get("source") or "nothing yet - open a recording or connect the board"))
        bench = st and st.get("connected") and st.get("image") == "bench_req" and st.get("bench")
        if bench:
            self.controls.pack(fill="x", pady=(14, 0))
            self.controls.on_tick(st)
        else:
            self.controls.pack_forget()
        self.events.delete(0, "end")
        log = (st or {}).get("log") if st else None
        if log:
            for ms, msg in screen_events(log, self.app.kit):
                self.events.insert("end", "[%8d ms] %s" % (ms, msg))
            self.ev_note.configure(text="Read from the firmware's log through the ST-LINK (about every 5 s). " +
                                        ("Start the self-test or a recording with the buttons above; its lines appear here."
                                         if bench else "Run the self-test or a recording with the board's buttons; its lines appear here."))
        else:
            self.ev_note.configure(text="Shown when the board is connected through the ST-LINK (Live board at the top).")
