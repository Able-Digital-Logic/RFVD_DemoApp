"""The board's menu state machine, ported from the firmware (firmwareDraft2/src/ui/ui_logic.c,
on_button / activate / set_screen / focus_next, and the item tables k_items_*).

Same items, same focus order, same button rules, same scanner-mode dialog. The carrier and the scanner
flag here belong to the PC copy: the firmware asks the app to change them (UIL_ACT_SET_CARRIER,
UIL_ACT_SCANNER_ON/OFF); this copy changes its own values, and nothing is sent to the board.

Left out on purpose: idle timeouts, the power-on splash timer, the temperature latch, and starting a
recording (RECORD held on the RECORD screen only reports what the board would do).
"""

SCR_POWER_ON, SCR_MAIN, SCR_RECORD, SCR_PAST, SCR_CAL, SCR_STATUS, SCR_SELFTEST, SCR_SERVICE = range(8)
SCREEN_NAME = {SCR_POWER_ON: "splash", SCR_MAIN: "main", SCR_RECORD: "record", SCR_PAST: "past", SCR_CAL: "cal",
               SCR_STATUS: "status", SCR_SELFTEST: "selftest", SCR_SERVICE: "service"}
SCREEN_ID = {v: k for k, v in SCREEN_NAME.items()}

CARRIER_NAMES = ["1.5 T 63.87 MHz", "MITS 64.00 MHz", "3 T 127.73 MHz", "MITS 128.00 MHz", "2.89 T 123.2 MHz"]
CARRIER_COUNT = len(CARRIER_NAMES)

# button events (ui_api.h btn_event_t)
REC_SHORT, REC_LONG, MARK_SHORT, MARK_LONG, BOTH_LONG = "record", "record_long", "mark", "mark_hold", "both_hold"

NAV_Y, NAV_H = 256, 60
BACK = (8, NAV_Y, 108, NAV_H, "back")


def nav_r(item_id):
    return (124, NAV_Y, 108, NAV_H, item_id)


ITEMS = {  # x, y, w, h, id : the firmware's k_items_* tables
    SCR_MAIN: [(8, 44, 224, 70, "main_record"), (8, 122, 108, 70, "main_past"), (124, 122, 108, 70, "main_cal"),
               (8, 200, 108, 70, "main_status"), (124, 200, 108, 70, "main_selftest")],
    SCR_RECORD: [(8, 44, 224, 64, "rec_carrier"), (8, 132, 224, 60, "rec_scanner"), BACK, nav_r("rec_start")],
    SCR_PAST: [BACK, nav_r("past_next")],
    SCR_SELFTEST: [BACK, nav_r("st_run")],
    SCR_CAL: [BACK], SCR_STATUS: [BACK], SCR_SERVICE: [BACK], SCR_POWER_ON: [],
}
DIALOG_ITEMS = [(8, NAV_Y, 108, NAV_H, "dlg_cancel"), nav_r("dlg_confirm")]
MAIN_TARGET = {"main_record": SCR_RECORD, "main_past": SCR_PAST, "main_cal": SCR_CAL, "main_status": SCR_STATUS,
               "main_selftest": SCR_SELFTEST}

# messages (uil_msg_t)
MSG_NONE, MSG_NO_SD, MSG_BUSY, MSG_LOW_BATT, MSG_HOLD_TO_START = "", "no_sd", "busy", "low_batt", "hold_to_start"


class MenuLogic:
    def __init__(self, carrier=0, scanner=False, sd_ready=True, past_count=1):
        self.screen = SCR_POWER_ON
        self.focus = 0
        self.dialog = False                # the scanner-mode confirmation
        self.msg = MSG_NONE
        self.past_page = 0
        self.display_on = True
        self.carrier = carrier % CARRIER_COUNT
        self.scanner = bool(scanner)
        self.sd_ready = sd_ready
        self.past_count = past_count
        self.events = []                   # what the board would do: ("start",), ("selftest",) ...

    # ---- helpers as in ui_logic.c
    def items(self):
        return DIALOG_ITEMS if self.dialog else ITEMS.get(self.screen, [])

    def set_screen(self, scr):
        self.screen, self.focus, self.dialog, self.msg = scr, 0, False, MSG_NONE
        if scr == SCR_PAST:
            self.past_page = 0

    def focus_next(self):
        n = len(self.items())
        if n:
            self.focus = (self.focus + 1) % n

    def sleep(self):
        self.display_on = False
        self.dialog = False

    def request_start(self):
        if not self.sd_ready:
            self.msg = MSG_NO_SD
            return
        self.msg = MSG_NONE
        self.events.append(("start",))     # the board: display off, then app_record_start()

    # ---- activation (a RECORD short press on the focused item, or a tap released on an item)
    def activate(self, idx):
        it = self.items()
        if idx < 0 or idx >= len(it):
            return
        iid = it[idx][4]
        if iid in MAIN_TARGET:
            self.set_screen(MAIN_TARGET[iid])
        elif iid == "back":
            self.set_screen(SCR_MAIN)
        elif iid == "rec_carrier":
            self.carrier = (self.carrier + 1) % CARRIER_COUNT          # UIL_ACT_SET_CARRIER
            self.msg = MSG_NONE
            self.events.append(("carrier", self.carrier))
        elif iid == "rec_scanner":
            if not self.scanner:                                       # it can only be switched on from here
                self.dialog = True
                self.focus = 0
        elif iid == "rec_start":
            self.request_start()
        elif iid == "past_next":
            pages = (self.past_count + 4) // 5
            if pages > 1:
                self.past_page = (self.past_page + 1) % pages
        elif iid == "st_run":
            self.events.append(("selftest",))
        elif iid == "dlg_cancel":
            self.dialog = False
            self.focus = 0
        elif iid == "dlg_confirm":
            self.dialog = False
            self.sleep()                                               # UI_OFF runs before SCANNER_ON
            self.scanner = True
            self.events.append(("scanner", True))

    # ---- buttons (on_button)
    def button(self, e):
        if not self.display_on:
            # Scanner mode: the screen may not wake on a press. RECORD held starts a run;
            # RECORD + MARK held 3 s leaves scanner mode and wakes the display. MARK alone does nothing.
            if not self.scanner:
                self.display_on = True                                 # a wake press is consumed
                return
            if e == REC_LONG:
                self.events.append(("start",))
            elif e == BOTH_LONG:
                self.scanner = False
                self.events.append(("scanner", False))
                self.display_on = True                                 # pend_wake: the next tick wakes it
            return
        if self.screen == SCR_POWER_ON:
            self.set_screen(SCR_MAIN)
            return
        if e == MARK_SHORT:
            self.focus_next()
        elif e == REC_SHORT:
            self.activate(self.focus)
        elif e == MARK_LONG:
            if self.dialog:
                self.dialog, self.focus = False, 0
            elif self.screen != SCR_MAIN:
                self.set_screen(SCR_MAIN)
        elif e == REC_LONG:
            if self.screen == SCR_RECORD and not self.dialog:
                self.request_start()
            elif self.screen != SCR_RECORD:
                self.set_screen(SCR_RECORD)
                self.msg = MSG_HOLD_TO_START
        elif e == BOTH_LONG:
            self.set_screen(SCR_SERVICE)

    # ---- touch: act on release inside the item the press began on (on_touch)
    def hit(self, x, y, slop=0):
        for i, (ix, iy, w, h, _id) in enumerate(self.items()):
            if ix - slop <= x < ix + w + slop and iy - slop <= y < iy + h + slop:
                return i
        return -1

    def tap(self, x, y):
        if not self.display_on:
            return
        if self.screen == SCR_POWER_ON:
            self.set_screen(SCR_MAIN)
            return
        i = self.hit(x, y)
        if i >= 0:
            self.focus = i
            self.activate(i)

    def take_events(self):
        ev, self.events = self.events, []
        return ev
