"""Emulated board screen: a PC copy of the firmware's screens (240 x 320, drawn at a scale).

Navigation, focus, the RECORD screen (carrier and scanner mode) and the scanner-mode dialog follow the
firmware's state machine (demo/ui_logic.py, a port of firmwareDraft2/src/ui/ui_logic.c). Items use the
firmware's coordinates and its focus style (4 px accent border and a '>' marker). Values come from the
board through the ST-LINK, from a recording, or from the kit's simulated board; a missing value shows '--'.
The carrier and scanner settings changed here belong to this PC copy: nothing is sent to the board.
"""
import tkinter as tk

from . import ui_logic as ul

W, H = 240, 320
HEAD = 36
CYAN, RED, WHITE, ORANGE, GREEN, GRAY, BLACK = "#00f0f0", "#f00000", "#f0f0f0", "#f0a000", "#00f000", "#c0c0c0", "#000000"
DARK = "#404040"
FONT = "Courier New"

TITLES = {ul.SCR_POWER_ON: "RFVD", ul.SCR_MAIN: "MAIN MENU", ul.SCR_STATUS: "STATUS", ul.SCR_SELFTEST: "SELF-TEST",
          ul.SCR_SERVICE: "SERVICE", ul.SCR_RECORD: "RECORD", ul.SCR_PAST: "PAST RUNS", ul.SCR_CAL: "CAL CHECK"}
RESULT_COL = {"PASS": GREEN, "WARN": ORANGE, "FAIL": RED, "SKIP": GRAY}
MSG_TEXT = {  # firmware ui.c, draw of the RECORD screen message
    ul.MSG_NO_SD: ("! NOT STARTED: no SD card", "Insert a card, wait for 'SD'", RED),
    ul.MSG_HOLD_TO_START: ("Hold RECORD 1.5 s again", "or tap START to record", CYAN),
}
DIALOG_LINES = ["For use inside the MRI bore.", "Display, touch and buck stay", "OFF until you leave the mode.",
                "Hold RECORD 1.5 s: start/stop", "Short MARK: mark (recording)", "Hold REC+MARK 3 s: leave mode",
                "  and wake the display (only", "  outside the bore).", "CONFIRM turns the display off."]


def v(d, key, fmt="%s", none="--"):
    x = d.get(key)
    if x is None:
        return none
    try:
        return fmt % x
    except (TypeError, ValueError):
        return str(x)


class EmulatedScreen(tk.Canvas):
    def __init__(self, master, scale=2.0, on_message=None, **kw):
        self.S = scale
        super().__init__(master, width=int(W * scale), height=int(H * scale), bg=BLACK, highlightthickness=0, **kw)
        self.m = ul.MenuLogic()
        self.data = {}
        self._source_key = None
        self.on_message = on_message or (lambda text: None)
        self.bind("<Button-1>", self._click)
        self.draw()

    # ------------------------------------------------------------------ data and input
    def set_data(self, data):
        self.data = data or {}
        key = (self.data.get("source"), self.data.get("carrier_index"))
        if key != self._source_key:                    # a new source: the copy starts from its carrier
            self._source_key = key
            if isinstance(self.data.get("carrier_index"), int):
                self.m.carrier = self.data["carrier_index"] % ul.CARRIER_COUNT
            self.m.past_count = max(1, len(self.data.get("past") or []))
            self.m.sd_ready = bool(self.data.get("sd_mounted", True))
        self.draw()

    @property
    def screen(self):
        return ul.SCREEN_NAME[self.m.screen]

    def go(self, name):
        """Open a screen directly (used by --shot)."""
        self.m.set_screen(ul.SCREEN_ID[name])
        self.m.display_on = True
        self.draw()

    def press(self, what):
        """what: 'mark', 'record', 'mark_hold', 'record_long', 'both_hold' (the firmware's button events)."""
        self.m.button(what)
        self._after_input()

    def _click(self, ev):
        self.m.tap(ev.x / self.S, ev.y / self.S)
        self._after_input()

    def _after_input(self):
        for e in self.m.take_events():
            self.on_message(self._event_text(e))
        self.draw()

    def _event_text(self, e):
        if e[0] == "carrier":
            return ("Carrier set to %s in this PC copy. On the board, the same press sets the carrier label of the "
                    "next recording." % ul.CARRIER_NAMES[e[1]])
        if e[0] == "scanner" and e[1]:
            return ("Scanner mode ON in this PC copy. The board would turn its display, touch and buck off now and "
                    "keep them off. Hold RECORD + MARK for 3 s (key S) to leave the mode.")
        if e[0] == "scanner":
            return "Scanner mode OFF. The display wakes again on the RECORD screen."
        if e[0] == "start":
            return ("On the board this starts a recording: the display turns off, and RECORD held 1.5 s stops it. "
                    "This PC copy does not start a recording.")
        if e[0] == "selftest":
            return ("The self-test runs on the board (SELF, then RUN). The PC reads its rows from the firmware log "
                    "through the ST-LINK and shows them here.")
        return str(e)

    # ------------------------------------------------------------------ drawing primitives (logical pixels)
    def _r(self, x, y, w, h, fill="", outline="", width=0):
        S = self.S
        self.create_rectangle(x * S, y * S, (x + w) * S, (y + h) * S, fill=fill, outline=outline, width=width * S)

    def _t(self, x, y, text, size=9, color=WHITE, bold=False, anchor="nw"):
        S = self.S
        self.create_text(x * S, y * S, text=text, fill=color, anchor=anchor,
                         font=(FONT, -int(round(size * S)), "bold" if bold else "normal"))

    def _item(self, idx, l1, l2=None, fg=WHITE, bg=BLACK, size1=12, size2=8):
        """One item as the firmware draws it: 2 px border, focus = 4 px accent border and '>'."""
        x, y, w, h, _id = self.m.items()[idx]
        focused = self.m.focus == idx
        edge = CYAN if focused else (WHITE if bg == BLACK else fg)
        self._r(x, y, w, h, fill=bg)
        bw = 4 if focused else 2
        self._r(x + bw / 2.0, y + bw / 2.0, w - bw, h - bw, outline=edge, width=bw)
        if focused:
            self._t(x + 6, y + h / 2.0, ">", size=12, color=fg, bold=True, anchor="w")
        cx = x + w / 2.0
        if l2 is None:
            self._t(cx, y + h / 2.0, l1, size=size1, color=fg, bold=True, anchor="center")
        else:
            self._t(cx, y + h / 2.0 - 8, l1, size=size1, color=fg, bold=True, anchor="center")
            self._t(cx, y + h / 2.0 + 12, l2, size=size2, color=fg, anchor="center")

    def _header(self, title):
        d = self.data
        self._r(0, 0, W, HEAD, fill=CYAN)
        self._t(4, HEAD / 2, title, size=14, color=BLACK, bold=True, anchor="w")
        self._t(150, HEAD / 2, v(d, "battery_pct", "%d%%"), size=10, color=BLACK, bold=True, anchor="w")
        self._t(205, HEAD / 2, "SD" if d.get("sd_mounted") else "", size=9, color=BLACK, bold=True, anchor="w")

    def _lines(self, y, rows, size=8.5, step=12.5, x=6):
        for row in rows:
            if row is None:
                y += step * 0.6
                continue
            text, color = (row, WHITE) if isinstance(row, str) else row
            self._t(x, y, text, size=size, color=color)
            y += step
        return y

    def _nav(self):
        """Draws every nav-bar item of the current screen (BACK, NEXT, RUN, START, CANCEL, CONFIRM)."""
        labels = {"back": ("< BACK", WHITE, BLACK), "past_next": ("NEXT >", WHITE, BLACK),
                  "st_run": ("RUN AGAIN" if self.data.get("selftest_rows") else "RUN", WHITE, BLACK),
                  "rec_start": ("START", WHITE, RED), "dlg_cancel": ("CANCEL", WHITE, BLACK),
                  "dlg_confirm": ("CONFIRM", BLACK, ORANGE)}
        for i, it in enumerate(self.m.items()):
            if it[4] in labels:
                l1, fg, bg = labels[it[4]]
                self._item(i, l1, fg=fg, bg=bg, size1=11)

    # ------------------------------------------------------------------ screens
    def draw(self):
        self.delete("all")
        m = self.m
        if not m.display_on:
            self._draw_dark()
        elif m.dialog:
            self._draw_dialog()
        else:
            getattr(self, "_draw_" + ul.SCREEN_NAME[m.screen])()
        st = self.data.get("board_state")
        if st and m.display_on:
            head, _sep, detail = st.partition(": ")
            if head in ("RECORDING", "SCANNER MODE"):
                # the board's own screen is dark in these states
                self._r(14, 118, 212, 74, fill=BLACK, outline=ORANGE, width=2)
                self._t(120, 134, head, size=13, color=ORANGE, bold=True, anchor="center")
                self._t(120, 153, detail or "the board's display is off", size=8, color=WHITE, anchor="center")
                if detail:
                    self._t(120, 166, "the board's display is off", size=7, color=WHITE, anchor="center")
                self._t(120, 180, self.data.get("board_state_src") or "from the firmware log", size=7, color=GRAY, anchor="center")
            else:
                # a notice in the header bar, as the newest event of the firmware log
                self._r(0, 0, W, HEAD, fill=ORANGE)
                self._t(4, 11, "! " + head, size=9, color=BLACK, bold=True, anchor="w")
                self._t(4, 26, (detail or "see the firmware log") + " (log)", size=7, color=BLACK, anchor="w")

    def _draw_dark(self):
        self._t(120, 130, "display off", size=10, color=DARK, anchor="center")
        if self.m.scanner:
            self._t(120, 150, "SCANNER MODE", size=11, color="#6a5000", bold=True, anchor="center")
            self._t(120, 175, "Hold RECORD + MARK 3 s", size=8, color=DARK, anchor="center")
            self._t(120, 188, "to leave the mode", size=8, color=DARK, anchor="center")
        self._t(120, 300, "PC copy: the board's screen is dark", size=7, color=DARK, anchor="center")

    def _draw_dialog(self):
        self._header("SCANNER?")
        self._t(8, 44, "SCANNER MODE", size=12, color=ORANGE, bold=True)
        self._lines(66, DIALOG_LINES, size=8, step=15, x=8)
        self._nav()

    def _draw_power_on(self):
        d = self.data
        self._header("RFVD")
        self._t(120, 70, "RFVD", size=18, color=CYAN, bold=True, anchor="center")
        self._t(120, 95, "SENSOR-D Rev6", size=11, color=WHITE, bold=True, anchor="center")
        self._t(120, 112, "RF voltage recorder", size=8, color=GRAY, anchor="center")
        self._lines(140, ["FW " + v(d, "fw"), "Battery " + v(d, "battery_pct", "%d %%"),
                          "SD: " + v(d, "sd_text"), "Carrier " + ul.CARRIER_NAMES[self.m.carrier]])
        self._t(120, 295, "Tap or press to start", size=8, color=GRAY, anchor="center")

    _draw_splash = _draw_power_on

    def _draw_main(self):
        self._header("MAIN MENU")
        subs = {"main_record": ("RECORD", ul.CARRIER_NAMES[self.m.carrier]), "main_past": ("PAST", "recordings"),
                "main_cal": ("CAL", "gain check"), "main_status": ("STATUS", "battery, SD"), "main_selftest": ("SELF", "test")}
        for i, it in enumerate(self.m.items()):
            l1, l2 = subs[it[4]]
            self._item(i, l1, l2, bg=RED if it[4] == "main_record" else BLACK, size1=14 if i == 0 else 13)
        self._t(6, 276, "MARK: next   RECORD: select", size=8, color=GRAY)
        self._t(6, 293, "Hold REC+MARK 3 s: service", size=8, color=GRAY)

    def _draw_status(self):
        d = self.data
        self._header("STATUS")
        self._t(6, 42, "Battery %s %s" % (v(d, "battery_pct", "%d%%"), v(d, "battery_v", "%.2f V")), size=11, bold=True)
        pct = d.get("battery_pct")
        self._r(6, 60, 150, 11, fill=DARK)
        if isinstance(pct, (int, float)):
            self._r(6, 60, 150 * max(0, min(100, pct)) / 100.0, 11, fill=GREEN)
        self._t(162, 60, v(d, "power_tag"), size=8, bold=True)
        rows = ["Board %s   MCU %s" % (v(d, "board_c", "%.1f C"), v(d, "mcu_c", "%.1f C")),
                "Air %s %s  Pack %s" % (v(d, "air_c", "%.1f C"), v(d, "rh", "%.0f %%RH"), v(d, "pack_c", "%.0f C")),
                "SD: " + v(d, "sd_text"),
                "Last error: " + v(d, "last_error", none="none")]
        y = self._lines(80, rows)
        cal = d.get("cal_lines") or []
        if cal:
            y = self._lines(y + 2, [("Calibration per carrier:", CYAN)])
            self._lines(y, [("%-16s %s" % (c, s), ORANGE if s == "MODEL" else GREEN) for c, s in cal], step=11.5)
        if d.get("bench_line"):
            self._t(6, 240, d["bench_line"], size=8, color=GRAY)
        self._nav()

    def _draw_selftest(self):
        d = self.data
        self._header("SELF-TEST")
        rows = d.get("selftest_rows") or []
        if not rows:
            self._lines(46, ["No self-test result yet.", None, "The self-test runs on the board:", "SELF, then RUN.", None,
                             "The PC reads the rows from", "the firmware log through", "the ST-LINK."])
        y = 44
        for res, text in rows[:9]:
            self._r(6, y, 30, 11, fill=RESULT_COL.get(res, GRAY))
            self._t(21, y + 5.5, res, size=7, color=BLACK, bold=True, anchor="center")
            self._t(42, y, text[:26], size=8.5)
            y += 23
        self._nav()

    def _draw_service(self):
        d = self.data
        self._header("SERVICE")
        rows = ["FW " + v(d, "fw"), "UID " + v(d, "uid"),
                "DEV %s REV %s" % (v(d, "dev", "0x%03X"), v(d, "rev", "0x%04X")),
                "Clock %s  Bus %s" % (v(d, "sysclk_mhz", "%.0f MHz"), v(d, "hclk_mhz", "%.0f MHz")),
                "32 kHz crystal: " + v(d, "lse"), "Reset cause: " + v(d, "reset_cause"), "Up " + v(d, "uptime"),
                "Supply mode: " + v(d, "supply_mode"), "Charging: " + v(d, "charging"), "+5V_A " + v(d, "v5a_v", "%.3f V"),
                "Scanner mode: " + ("on" if self.m.scanner else "off")]
        self._lines(44, rows, size=8, step=12)
        self._nav()

    def _draw_record(self):
        d, m = self.data, self.m
        self._header("RECORD")
        self._item(0, ul.CARRIER_NAMES[m.carrier], "CARRIER: tap for next", size1=11)
        self._t(8, 114, d.get("record_cal") or "Cal: MODEL values (not measured)", size=8, color=ORANGE)
        self._item(1, "[X] SCANNER MODE" if m.scanner else "[ ] SCANNER MODE", "in the bore: display off", size1=10)
        if m.msg in MSG_TEXT:
            m1, m2, col = MSG_TEXT[m.msg]
            self._lines(198, [(m1, col), m2], size=8, step=13)
        else:
            self._lines(198, ["Tap START or hold RECORD 1.5 s", "SD: " + v(d, "sd_text"), "Last " + v(d, "last_run")], size=8, step=13)
        self._nav()

    def _draw_past(self):
        d, m = self.data, self.m
        self._header("PAST RUNS")
        sess = d.get("past") or []
        pages = max(1, (len(sess) + 4) // 5)
        page = m.past_page % pages
        y = 42
        for name, info in sess[page * 5:(page + 1) * 5]:
            self._t(6, y, name, size=10, bold=True)
            self._t(6, y + 15, info, size=8)
            y += 38
        if not sess:
            self._lines(46, ["No recordings found."])
        self._t(6, 236, "Page %d of %d, %d sessions" % (page + 1, pages, len(sess)), size=8)
        if d.get("past_note"):
            self._t(6, 248, "(%s: the board's list is on its card)" % d["past_note"], size=6.5, color=GRAY)
        self._nav()

    def _draw_cal(self):
        self._header("CAL CHECK")
        rows = ["Session gain check on J701:", "1 J701 to the bench RF source", "2 USB to the PC; run the",
                "  rfvd_cal.py session check", "3 Set +5, +10, +17 dBm on cue", None,
                ("Needs USB: not part of the", ORANGE), ("bring-up kit. Not used here.", ORANGE), None,
                "Carrier " + ul.CARRIER_NAMES[self.m.carrier]]
        self._lines(44, rows, size=8, step=12)
        self._nav()
