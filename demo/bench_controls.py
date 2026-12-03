"""Buttons that drive the measurement firmware rfvd-rev6-0.1.1-c1 through its request block g_bench_req.

Each button writes one request word into the board's RAM, after a confirmation. The firmware then does what its
own button does (bench_req.c). Nothing is flashed, and nothing is written while another request runs.
"""
from tkinter import messagebox, ttk

from . import bench_req as br
from . import style

CONFIRM = {
    br.REQ_SELFTEST: (
        "Run the board's full self-test now?\n\n"
        "The PC writes request 1 into the board's RAM. The board then runs the same test as SELF, then RUN on its "
        "screen: power, temperatures, charger, buffer memory, card, both ADCs, display and touch.\n\n"
        "The card test writes an 8 MiB test file to the card and then deletes it. The board's main loop stops for "
        "up to about 12 s.\n\nNothing is flashed."),
    br.REQ_REC_START: (
        "Start a recording on the board?\n\n"
        "The PC writes request 2 into the board's RAM: the same as the START of the RECORD screen. "
        "Carrier: {carrier} (as set on the board; the PC cannot change it).\n\n"
        "The board writes about 3.4 MB/s to the card (about 12 GB per hour) until you stop it.{extra}\n\nNothing is flashed."),
    br.REQ_REC_STOP: (
        "Stop the recording?\n\n"
        "The PC writes request 3: the same as holding RECORD. The board first finishes writing to the card "
        "(up to 20 s)."),
}


def can_request(app, st):
    """(allowed, reason) for a new request from the PC."""
    link = app.link
    if link is None or app.simulated:
        return False, ""
    if not (st and st.get("connected") and st.get("image") == "bench_req" and st.get("bench")):
        return False, "Shown when the board runs the measurement firmware 0.1.1-c1."
    if link.job_progress is not None:
        return False, "A request is running."
    b = st["bench"]
    if b["request"] or b["busy"]:
        return False, "The board is busy with request %d." % (b["request"] or b["busy"])
    return True, ""


def is_recording(b):
    return bool(b) and (b["app_state"] == 1 or b["rec_state"] in (1, 2, 3))


class BenchControls(ttk.Frame):
    def __init__(self, master, app, selftest=True, record=True, style_name="Card.TFrame"):
        super().__init__(master, style=style_name)
        self.app = app
        ttk.Label(self, text="Drive the board through the ST-LINK", style="Card.TLabel", font=style.UI_BOLD).pack(anchor="w")
        ttk.Label(self, style="CardMuted.TLabel", wraplength=440, justify="left",
                  text="Each button writes one request word into the board's RAM, after a confirmation. The firmware "
                       "then does what its own button does. Nothing is flashed.").pack(anchor="w", pady=(0, 6))
        row = ttk.Frame(self, style=style_name)
        row.pack(fill="x")
        self.btns = {}
        if selftest:
            self.btns[br.REQ_SELFTEST] = ttk.Button(row, text="Run the self-test", command=lambda: self.ask(br.REQ_SELFTEST))
        if record:
            self.btns[br.REQ_REC_START] = ttk.Button(row, text="Start recording", command=lambda: self.ask(br.REQ_REC_START))
            self.btns[br.REQ_REC_STOP] = ttk.Button(row, text="Stop recording", command=lambda: self.ask(br.REQ_REC_STOP))
        for b in self.btns.values():
            b.pack(side="left", padx=(0, 4), expand=True, fill="x")
        self.prog = ttk.Progressbar(self, maximum=1.0, length=300)
        self.text = ttk.Label(self, text="", style="CardMuted.TLabel", wraplength=440, justify="left")
        self.text.pack(anchor="w", pady=(4, 0))

    def ask(self, n):
        st, _ = self.app.live_state()
        ok, why = can_request(self.app, st)
        if not ok:
            messagebox.showinfo("Board request", why or "Not available now.")
            return
        b = st["bench"]
        extra = ""
        im = self.app.link.fw_images.get(st.get("bench_image"))
        if n == br.REQ_REC_START and im is not None and not im.get("records", True):
            extra = "\n\nNote: " + im.get("note", "this file does not record on board 1.")
        text = CONFIRM[n].format(carrier=br.CARRIER.get(b["carrier"], "#%d" % b["carrier"]), extra=extra)
        if messagebox.askokcancel("Board request: " + br.REQ_TEXT[n], text):
            self.app.link.submit("bench_request", number=n)

    def on_tick(self, st):
        ok, why = can_request(self.app, st)
        b = (st or {}).get("bench")
        rec = is_recording(b)
        for n, btn in self.btns.items():
            allowed = ok and (n == br.REQ_REC_STOP and rec or n != br.REQ_REC_STOP and not rec and b["app_state"] == 0)
            btn.configure(state="normal" if allowed else "disabled")
        link = self.app.link
        if link is not None and link.job_progress is not None and st and st.get("image") == "bench_req":
            self.prog.pack(fill="x", pady=(6, 0), before=self.text)
            self.prog["value"] = link.job_progress["fraction"]
            self.text.configure(text=link.job_progress["text"])
        else:
            self.prog.pack_forget()
            self.text.configure(text=getattr(self.app, "bench_msg", "") or why)


def result_message(res):
    """(text, is_problem) for a finished bench_request job."""
    if not res.get("ok"):
        return "The request did not finish: %s" % res.get("error"), True
    n, d = res["number"], res["values"]
    rc = d["last_rc"]
    msg = br.MSG.get(d["last_msg"], "")
    if n == br.REQ_SELFTEST:
        text = "Self-test done in %.1f s: %d PASS, %d WARN, %d FAIL." % (d["st_ms"] / 1000.0, d["st_pass"], d["st_warn"], d["st_fail"])
        return (text if rc == 0 else text + " Result code: %s." % br.rc_text(rc)), d["st_fail"] > 0 or rc not in (0,)
    if n == br.REQ_REC_START:
        if rc == 0:
            return "Recording started: %s, folder %s." % (br.CARRIER.get(d["carrier"], "?"), d["session_dir"] or "?"), False
        return "The board refused the start: %s%s." % (br.rc_text(rc), ", " + msg if msg else ""), True
    if n == br.REQ_REC_STOP:
        if rc == 0:
            return "Recording stopped: %d s, %s on the card, %d gaps." % (d["record_seconds"], br.fmt_bytes(d["bytes"]), d["gaps"]), False
        return "The board refused the stop: %s." % br.rc_text(rc), True
    return "Request %d: %s." % (n, br.rc_text(rc)), rc != 0
