"""Live link to the board through the ST-LINK (or to the kit's simulated board for rehearsal).

Every access goes through the kit's own classes (rfvd_board.StLink / SimBoard and rfvd_board.Board):
 - reads only, while the board runs (hot plug, no reset);
 - the only writes are the storage-test requests of E7, and Board.request() first checks which firmware
   runs, so a request never goes to a wrong address;
 - this module never flashes a real board. Firmware is loaded with the kit's own program.
"""
import queue
import threading
import time

POLL_S = 1.5          # one read of the bring-up block; each read starts STM32_Programmer_CLI (about 1 s)
LOG_POLL_S = 3.0      # the measurement firmware gives only its log


class LiveLink(threading.Thread):
    """Polls the board in the background. The UI reads `state` and `temps` and never waits on the link."""

    def __init__(self, kit, mode, cli=None, freq_khz=1000):
        super().__init__(daemon=True)
        self.kit, self.mode = kit, mode                  # mode: "stlink" or "sim"
        rb = kit.rb
        if mode == "sim":
            self.link = rb.SimBoard(kit.manifest, image="bench")
        else:
            self.link = rb.StLink(cli=cli, freq_khz=freq_khz)
        self.board = rb.Board(self.link, kit.manifest, kit.fw_dir)
        self.lock = threading.Lock()
        self.state = {"connected": False, "image": None, "error": None, "snap": None, "log": "", "t": None}
        self.temps = []                                  # (time.time(), board temperature °C)
        self.jobs = queue.Queue()
        self.stop_flag = threading.Event()
        self.job_progress = None                         # set by a running job: dict(text, fraction)
        self.job_result = None

    @property
    def simulated(self):
        return self.mode == "sim"

    def stop(self):
        self.stop_flag.set()

    # ------------------------------------------------------------------ polling
    def run(self):
        image = None
        while not self.stop_flag.is_set():
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                job = None
            if job is not None:
                self._run_job(job)
                image = None
                continue
            try:
                if image in ("bench", "storage"):
                    try:
                        snap = self.board.snapshot(image)
                    except self.kit.rb.BoardError as e:
                        if "does not answer as" not in str(e):
                            raise
                        image = None
                        continue
                    self._publish(image, snap, None)
                    self.stop_flag.wait(POLL_S)
                    continue
                image, snap = self.board.identify()
                if image is None:
                    key, text = self.board.read_log_any()
                    if key is not None and key.startswith("measure"):
                        image = "measure"
                        self._publish("measure", None, text)
                        self.stop_flag.wait(LOG_POLL_S)
                        image = None                      # identify again: the image may change
                        continue
                    self._error("the board answers, but not as any firmware of the kit")
                    self.stop_flag.wait(POLL_S)
                    continue
                self._publish(image, snap, None)
                self.stop_flag.wait(POLL_S)
            except Exception as e:                       # BoardError, programmer missing, head lifted
                self._error(str(e))
                image = None
                self.stop_flag.wait(2.0)

    def _publish(self, image, snap, log_text):
        with self.lock:
            self.state.update(connected=True, image=image, error=None, t=time.time())
            if snap is not None:
                self.state["snap"] = snap
                b = snap.get("g_bringup_3b", {})
                if b.get("tmp117_ok"):
                    self.temps.append((time.time(), b.get("tmp117_centi_c", 0) / 100.0))
                    del self.temps[:-2400]
            if log_text is not None:
                self.state["log"] = log_text

    def _error(self, text):
        with self.lock:
            self.state.update(connected=False, error=text, t=time.time())

    def snapshot_state(self):
        with self.lock:
            return dict(self.state), list(self.temps)

    # ------------------------------------------------------------------ jobs
    def submit(self, name, **kw):
        self.job_result = None
        self.job_progress = {"text": "waiting for the link", "fraction": 0.0}
        self.jobs.put((name, kw))

    def _run_job(self, job):
        name, kw = job
        try:
            if name == "storage_test":
                self.job_result = {"ok": True, "values": self._storage_test()}
            elif name == "sim_flash":
                if not self.simulated:
                    raise RuntimeError("the app never flashes a real board; use the kit's program")
                self.board.flash(kw["image"])        # the kit checks the file, then the simulated board switches
                self.job_result = {"ok": True, "values": {"flashed": kw["image"]}}
            else:
                raise RuntimeError("unknown job %s" % name)
        except Exception as e:
            self.job_result = {"ok": False, "error": str(e)}
        finally:
            self.job_progress = None

    def _req(self, n, timeout):
        return self.board.request("storage", "g_bringup_3c", n, timeout_s=timeout)["g_bringup_3c"]

    def _storage_test(self):
        """The request sequence of the kit's E7 (rfvd_experiments._e7_psram and _e7_card), with progress.
        The storage firmware must already run; Board.request() checks that before every write."""
        img, _ = self.board.identify()
        if img != "storage":
            raise RuntimeError("the board does not run the storage test firmware (it runs: %s). "
                               "Load it with the kit's program first." % (img or "no kit firmware"))
        prog = lambda text, f: setattr(self, "job_progress", {"text": text, "fraction": f})
        o, rcs = {}, []
        prog("memory chip: identity", 0.02)
        c = self._req(1, 30.0)
        rcs.append(c["last_rc"])
        o.update(ps_id=c["psram_id"][:4], ps_init=c["psram_init_rc"])
        prog("memory chip: quick test", 0.06)
        c = self._req(2, 30.0)
        rcs.append(c["last_rc"])
        o.update(ps_quick=c["psram_test_result"], ps_quick_text=c["psram_test_text"])
        passes = fails = 0
        for i in range(10):
            prog("memory chip: full 8 MiB test %d of 10" % (i + 1), 0.10 + 0.06 * i)
            c = self._req(3, 60.0)
            rcs.append(c["last_rc"])
            if c["psram_full_result"] == 1:
                passes += 1
            else:
                fails += 1
            o.update(ps_full_pass=passes, ps_full_fail=fails)
        o.update(ps_full_ms=c["psram_full_ms"], ps_full_text=c["psram_full_text"], ps_burst_us=c["psram_max_burst_us"],
                 ps_rc="none" if not any(rcs) else ", ".join(str(r) for r in rcs if r))
        prog("card: detect, start-up, mount", 0.72)
        c = self._req(4, 90.0)
        o.update(sd_cd=c["sd_cd_pin"], sd_state=c["sd_state"], sd_gb=round(c["sd_sectors"] * 512 / 1e9, 1),
                 sd_free_gb=round(c["sd_free_bytes"] / 1e9, 1))
        if c["sd_state"] == 2:
            prog("card: 1 MiB write and read test", 0.80)
            c = self._req(5, 180.0)
            w, r = speeds(c["sd_test_text"])
            o.update(sd_test=c["sd_test_result"], sd_text=c["sd_test_text"], sd_write=w, sd_read=r)
            prog("card: unmount", 0.95)
            c = self._req(6, 30.0)
            o["sd_end"] = c["sd_state"]
        prog("done", 1.0)
        return o


def speeds(text):
    """Write and read speed in MB/s from the card test text, for example 'W 9.6 R 11.4 MB/s'."""
    w = r = None
    toks = (text or "").replace("/", " ").split()
    for i, tok in enumerate(toks[:-1]):
        try:
            v = float(toks[i + 1])
        except ValueError:
            continue
        if tok.upper() == "W" and w is None:
            w = v
        elif tok.upper() == "R" and r is None:
            r = v
    return w, r


def screen_events(log_text, kit):
    """What the firmware log says about the screen and recordings: newest first, at most 8 lines."""
    out = []
    for ms, msg in kit.rb.log_lines(log_text or ""):
        if msg.startswith("ui: ") or msg.startswith("record ") or msg.startswith("recording "):
            out.append((ms, msg))
    return out[-8:][::-1]


def screen_state_from_log(log_text, kit):
    """RECORDING / RUN ENDED / SCANNER MODE / None from the newest ui and record lines of the log."""
    for _ms, msg in screen_events(log_text, kit):
        if msg.startswith("ui: scanner mode on"):
            return "SCANNER MODE"
        if msg.startswith("ui: scanner mode off"):
            return None
        if msg.startswith("record stop") or msg.startswith("ui: stop"):
            return "RUN ENDED"
        if msg.startswith("record start") or msg.startswith("ui: start"):
            return "RECORDING"
    return None
