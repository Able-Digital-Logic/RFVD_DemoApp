"""Live link to the board through the ST-LINK (or to the kit's simulated board for rehearsal).

Every access goes through the kit's own classes (rfvd_board.StLink / SimBoard and rfvd_board.Board):
 - reads only, while the board runs (hot plug, no reset);
 - the only writes are request words that the operator starts with a button: the storage-test requests of E7
   (Board.request() first checks which firmware runs), and the self-test / record start / record stop requests
   of the measurement firmware rfvd-rev6-0.1.1-c1 (demo/bench_req.py first checks its block: magic, version, size);
 - this module never flashes a real board. Firmware is loaded with the kit's own program.
"""
import hashlib
import os
import queue
import re
import threading
import time

from . import bench_req as br

POLL_S = 1.5          # one read of the bring-up block; each read starts STM32_Programmer_CLI (about 1 s)
LOG_POLL_S = 3.0      # the measurement firmware gives only its log
LOG_EVERY = 3         # bench and storage firmware: read their log too, every 3rd poll (about every 5 s)

# Read-only diagnosis of a board that runs no kit firmware (all reads in hot-plug mode: no reset, no halt).
FLASH_BASE = 0x08000000
FP_BYTES = 1024                   # the first 1 KiB of flash (vector table) tells the kit's five files apart
VERSION_SCAN = 0x40000            # search the first 256 KiB of flash for the version text
VERSION_TAG = b"rfvd-rev6-"
LOG_SCAN = ((0x24000000, 0x30000), (0x20000000, 0x20000))   # AXI SRAM, then DTCM: where a log ring can be
LOG_LINE = re.compile(rb"\[\s*\d{1,10}\] ")
LOG_WINDOW = 0x2400               # bytes read around a log ring that was found (the kit's rings are 0x2000)
BENCH_RETRY_S = 15.0              # look again for the measurement firmware's request block (one read) this often
BENCH_START_RETRY_S = 2.0         # the block reads 0 for about 1 s after a reset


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
        self.state = {"connected": False, "image": None, "error": None, "snap": None, "log": "", "t": None,
                      "bench": None, "bench_image": None}
        self.temps = []                                  # (time.time(), board temperature °C)
        self.jobs = queue.Queue()
        self.stop_flag = threading.Event()
        self.job_progress = None                         # set by a running job: dict(text, fraction)
        self.job_result = None
        self.diagnosis = None                            # result of diagnose(): what is on the board
        self.unknown_log = None                          # (address, size) of a log ring found in RAM
        self.log_image = "not in the kit"                # the name shown for a log found by the diagnosis
        self.relaxed_image = None                        # a kit file whose identity check failed: values shown read only
        self.fw_images = br.load_images()                # firmware with the request block g_bench_req (not in the kit copy)
        self.bench = None                                # (address, image key or None) of a confirmed g_bench_req
        self._bench_next = 0.0                           # when to look for g_bench_req again
        self.temp_series = {"board": [], "air": [], "die": []}   # (time.time(), °C) of the live temperature statics
        self._temps_seen = None                          # (values, time) of the last change, to tell a stopped task

    @property
    def simulated(self):
        return self.mode == "sim"

    def stop(self):
        self.stop_flag.set()

    # ------------------------------------------------------------------ polling
    def run(self):
        image = None
        polls = 0
        while not self.stop_flag.is_set():
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                job = None
            if job is not None:
                self._run_job(job)
                if not (job[0] == "bench_request" and image == "bench_req"):
                    image = None
                continue
            try:
                if image == "bench_req":
                    try:
                        d = br.read(self.link, self.bench[0])
                    except br.BenchError:
                        image, self.bench = None, None    # reset or other firmware: identify again
                        self._bench_next = 0.0
                        continue
                    polls += 1
                    log_text = None
                    if self._bench_spec().get("window"):          # log, temperatures and battery in one read
                        if polls % 2 == 1:
                            log_text = self._poll_statics()
                    elif polls % LOG_EVERY == 1:
                        log_text = self._read_log_at(self._bench_log())
                    self._publish_bench(d, log_text)
                    self.stop_flag.wait(POLL_S)
                    continue
                if image in ("bench", "storage"):
                    try:
                        snap = self.board.snapshot(image)
                    except self.kit.rb.BoardError as e:
                        if "does not answer as" not in str(e):
                            raise
                        image = None
                        continue
                    log_text = None
                    polls += 1
                    if polls % LOG_EVERY == 1:          # the bench firmware logs its self-test rows and UI events
                        try:
                            log_text = self.board.read_log(image)
                        except self.kit.rb.BoardError:
                            log_text = None
                    self._publish(image, snap, log_text)
                    self.stop_flag.wait(POLL_S)
                    continue
                polls = 0
                if not self.simulated and time.time() >= self._bench_next:
                    found = self._find_bench()
                    if found is not None:
                        image = "bench_req"
                        continue
                if self.relaxed_image is not None:        # kit file in flash, identity check failed: read only
                    img = self.relaxed_image
                    try:
                        snap = self.board.snapshot(img, strict=False)
                    except self.kit.rb.BoardError:
                        snap = None
                    if snap is not None and (snap["g_bringup_3a"]["dev_rev"] & 0xFFF) == 0x450:
                        if self.kit.rb.Board._is_ours(snap["g_bringup_3a"]):
                            self.relaxed_image = None     # the check passes again: back to the normal path
                            image = img
                            continue
                        polls += 1
                        log_text = None
                        if polls % LOG_EVERY == 1:
                            try:
                                log_text = self.board.read_log(img)
                            except self.kit.rb.BoardError:
                                log_text = None
                        self._publish(img, snap, log_text, relaxed=True)
                        self.stop_flag.wait(POLL_S)
                        continue
                    self.relaxed_image = None
                if self.unknown_log is not None:          # a log found by the diagnosis (measurement or foreign firmware)
                    text = self._read_unknown_log()
                    if text:
                        self._publish(self.log_image, None, text)
                        self.stop_flag.wait(LOG_POLL_S)
                        continue
                    self.unknown_log = None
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
                    if self.diagnosis is None:
                        self._set_diagnosis(self.diagnose())   # once per connection; read only
                    self.stop_flag.wait(POLL_S)
                    continue
                self._publish(image, snap, None)
                self.stop_flag.wait(POLL_S)
            except Exception as e:                       # BoardError, programmer missing, head lifted
                self._error(str(e))
                image = None
                self.stop_flag.wait(2.0)

    # ------------------------------------------------------------------ read-only diagnosis
    def _kit_fingerprints(self):
        if getattr(self, "_fps", None) is None:
            fps = {}
            for key, im in self.kit.manifest["images"].items():
                try:
                    base, data = load_hex(os.path.join(self.kit.fw_dir, im["file"]))
                except (OSError, ValueError):
                    continue
                i = data.find(VERSION_TAG)
                ver = data[i:i + 40].split(b"\0")[0].split(b"\r")[0].decode("ascii", "replace") if i >= 0 else None
                fps[key] = {"file": im["file"], "head": data[:FP_BYTES] if base == FLASH_BASE else None, "version": ver}
            self._fps = fps
        return self._fps

    def diagnose(self):
        """What runs on the board, read only: the kit's RAM blocks, the flash against the kit's files, the version
        text in flash, and a log ring anywhere in RAM. Nothing is written, nothing is reset."""
        rb = self.kit.rb
        d = {"ram": [], "ram_fields": {}, "flash": None, "version": None, "log_at": None, "log_lines": 0, "errors": []}
        for key, im in self.kit.manifest["images"].items():
            if (im.get("vars") or {}).get("g_bringup_3a"):
                try:
                    self.board.snapshot(key)
                    d["ram"].append((key, "answers as this firmware"))
                except rb.BoardError as e:
                    msg = str(e)
                    d["ram"].append((key, msg.split("Read: ", 1)[1].rstrip(".") if "Read: " in msg else msg))
                try:                                       # the same block, judged field by field (read only)
                    a = self.board.snapshot(key, strict=False)["g_bringup_3a"]
                    if (a["dev_rev"] & 0xFFF) == 0x450:
                        d["ram_fields"][key] = {"sysclk_hz": a["sysclk_hz"], "hclk_hz": a["hclk_hz"], "hse_ready": a["hse_ready"],
                                                "hsi_on": a["hsi_on"], "uptime_s": a["uptime_s"], "reset_cause": a["reset_cause"]}
                except (rb.BoardError, KeyError):
                    pass
        if d["ram_fields"]:
            time.sleep(2.2)                                # is the firmware running? its up time must count on
            for key, f in d["ram_fields"].items():
                try:
                    f["uptime_later_s"] = self.board.snapshot(key, strict=False)["g_bringup_3a"]["uptime_s"]
                except (rb.BoardError, KeyError):
                    f["uptime_later_s"] = None
        try:
            head = self.link.read(FLASH_BASE, FP_BYTES)
            fps = self._kit_fingerprints()
            match = [k for k, fp in fps.items() if fp["head"] is not None and fp["head"] == head]
            h = hashlib.sha256(head).hexdigest()
            extra = [k for k, im in self.fw_images.items() if im.get("head_sha256") == h]
            d["flash"] = match[0] if match else extra[0] if extra else ("empty" if head == b"\xff" * FP_BYTES else "not a kit file")
            if match:
                d["version"] = fps[match[0]]["version"]
            elif extra:
                d["version"] = self.fw_images[extra[0]]["version"]
            else:
                blob = self.link.read(FLASH_BASE, VERSION_SCAN)
                i = blob.find(VERSION_TAG)
                if i >= 0:
                    d["version"] = blob[i:i + 40].split(b"\0")[0].split(b"\r")[0].split(b"\n")[0].decode("ascii", "replace")
        except rb.BoardError as e:
            d["errors"].append("flash: %s" % e)
        for (addr, _n), _keys in br.addresses(self.fw_images).items():
            try:
                br.read(self.link, addr)
                d["bench_block"] = "answers (BRQ1) at 0x%08X" % addr
            except br.BenchError as e:
                d["bench_block"] = "0x%08X: %s" % (addr, e)
            except rb.BoardError as e:
                d["errors"].append("request block: %s" % e)
        if d["flash"] in self.fw_images:                   # known address: no scan needed
            lg = self.fw_images[d["flash"]]["log"]
            a, n = int(lg["buf"][0], 16), int(lg["buf"][1], 16)
            try:
                d["log_lines"] = len(parse_ring(self.link.read(a, n)))
                d["log_at"] = (a, n)
            except rb.BoardError as e:
                d["errors"].append("log: %s" % e)
        for base, size in (() if d["log_at"] else LOG_SCAN):
            try:
                blob = self.link.read(base, size)
            except rb.BoardError as e:
                d["errors"].append("RAM 0x%08X: %s" % (base, e))
                continue
            at = find_log_window(blob, base)
            if at is not None:
                d["log_at"] = at
                d["log_lines"] = len(parse_ring(self.link.read(at[0], at[1])))
                break
        d["advice"] = diagnosis_advice(d, self.kit, self.fw_images)
        return d

    def _set_diagnosis(self, d):
        self.diagnosis = d
        self.unknown_log = d.get("log_at")
        fl = d.get("flash")
        images = self.kit.manifest["images"]
        self.log_image = fl if fl in images else ("measurement firmware 0.1.1-c1" if fl in self.fw_images else "not in the kit")
        # flash holds a kit file with a bring-up block whose device ID answers: show its values, read only
        self.relaxed_image = fl if (fl in images and fl in d.get("ram_fields", {})) else None
        with self.lock:
            self.state["diagnosis"] = d

    def _read_unknown_log(self):
        a, n = self.unknown_log
        try:
            lines = parse_ring(self.link.read(a, n))
        except self.kit.rb.BoardError:
            return ""
        return "".join("[%7d] %s\n" % (ms, msg) for ms, msg in lines)

    # ------------------------------------------------------------------ measurement firmware 0.1.1-c1 (g_bench_req)
    def _find_bench(self):
        """Look for g_bench_req at the addresses of the known images (one read each). On success set self.bench
        and publish. The first 1 KiB of flash then tells which file it is."""
        for (addr, _n), keys in br.addresses(self.fw_images).items():
            try:
                d = br.read(self.link, addr)
            except br.BenchError as e:
                # 'starting' is also what plain zero RAM reads: retry soon, but do not count it as found
                self._bench_next = time.time() + (BENCH_START_RETRY_S if "starting" in str(e) else BENCH_RETRY_S)
                continue
            key = None
            try:
                h = hashlib.sha256(self.link.read(FLASH_BASE, FP_BYTES)).hexdigest()
                key = next((k for k in keys if self.fw_images[k].get("head_sha256") == h), None)
            except self.kit.rb.BoardError:
                pass
            self.bench = (addr, key)
            self.unknown_log, self.relaxed_image = None, None
            log_text = self._slow_refresh()
            with self.lock:
                self.state["diagnosis"] = None
                self.state["log"] = log_text or ""
            self.diagnosis = None
            self._publish_bench(d, log_text)
            return d
        return None

    def _bench_spec(self):
        """The fw_images.json entry of the confirmed file, or {} when the file is not identified."""
        return self.fw_images.get(self.bench[1] if self.bench else None) or {}

    def _poll_statics(self):
        """One read of the statics window of the Board1 file: the log ring, the temperatures and the battery.
        Their addresses are valid for that exact file only (the flash fingerprint names it); each part is checked
        before it is shown. Returns the log text, or None on a read error."""
        spec = self._bench_spec()
        try:
            get = br.window_reader(self.link, spec["window"])
        except self.kit.rb.BoardError:
            return None
        lg = spec["log"]
        buf_a, buf_n = int(lg["buf"][0], 16), int(lg["buf"][1], 16)
        head = int.from_bytes(get(int(lg["head"], 16), 4), "little")
        raw = get(buf_a, buf_n)
        raw = raw[head % buf_n:] + raw[:head % buf_n] if head >= buf_n else raw[:head]
        log_text = raw.decode("ascii", "replace")
        now = time.time()
        t = br.decode_temps(get, spec["temps"]) if "temps" in spec else None
        bad_t = br.temps_check(t, log_text) if t else "no address for this file"
        if bad_t is None:
            sig = (t["rtc"], t["tmp117_c"], t["mcu_die_c"])
            if self._temps_seen is None or self._temps_seen[0] != sig:
                self._temps_seen = (sig, now)
            t["stale_s"] = now - self._temps_seen[1]
            if t["stale_s"] < 15.0:
                for k, ok, v in (("board", t["tmp117_ok"], t["tmp117_c"]), ("air", t["sht40_ok"], t["sht40_c"]),
                                 ("die", True, t["mcu_die_c"])):
                    if ok:
                        self.temp_series[k].append((now, v))
                        del self.temp_series[k][:-2400]
        b = br.decode_battery(get, spec["battery"]) if "battery" in spec else None
        bad_b = br.battery_check(b) if b else "no address for this file"
        with self.lock:
            self.state["live_temps"] = t if bad_t is None else None
            self.state["live_temps_problem"] = bad_t
            self.state["temp_series"] = {k: list(v) for k, v in self.temp_series.items()}
            self.state["live_battery"] = b if bad_b is None else None
            self.state["live_battery_problem"] = bad_b
        return log_text

    def _slow_refresh(self):
        """The log (and, for the Board1 file, temperatures and battery) right now."""
        if self._bench_spec().get("window"):
            return self._poll_statics()
        return self._read_log_at(self._bench_log())

    def _bench_log(self):
        key = self.bench[1] if self.bench else None
        im = self.fw_images.get(key) or next(iter(self.fw_images.values()))   # all known images share one log address
        return im["log"]

    def _read_log_at(self, lg):
        """The log text of a ring with a known address (as rfvd_board.Board.read_log), or None on a read error."""
        try:
            buf_a, buf_n, head_a = int(lg["buf"][0], 16), int(lg["buf"][1], 16), int(lg["head"], 16)
            head = int.from_bytes(self.link.read(head_a, 4), "little")
            raw = self.link.read(buf_a, buf_n)
        except self.kit.rb.BoardError:
            return None
        raw = raw[head % buf_n:] + raw[:head % buf_n] if head >= buf_n else raw[:head]
        return raw.decode("ascii", "replace")

    def bench_label(self, key=None):
        key = key if key is not None else (self.bench[1] if self.bench else None)
        if key in self.fw_images:
            im = self.fw_images[key]
            return "%s, %s" % (im["file"].split(" (")[0], im["version"])
        return "firmware with the request block (BRQ1), file not identified"

    def _publish_bench(self, d, log_text):
        with self.lock:
            self.state.update(connected=True, image="bench_req", error=None, t=time.time(), relaxed=False, snap=None,
                              bench=d, bench_image=self.bench[1] if self.bench else None, bench_label=self.bench_label(),
                              bench_addr=self.bench[0] if self.bench else None)
            if log_text is not None:
                self.state["log"] = log_text

    def _publish(self, image, snap, log_text, relaxed=False):
        with self.lock:
            self.state.update(connected=True, image=image, error=None, t=time.time(), relaxed=relaxed, bench=None,
                              live_temps=None, live_temps_problem=None, live_battery=None, live_battery_problem=None)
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
            self.state.update(connected=False, error=text, t=time.time(), bench=None, live_temps=None, live_battery=None)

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
            if name == "diagnose":
                d = self.diagnose()
                self._set_diagnosis(d)
                self.job_result = {"job": name, "ok": True, "values": {"diagnosis": True}}
            elif name == "storage_test":
                self.job_result = {"job": name, "ok": True, "values": self._storage_test()}
            elif name == "bench_request":
                n = kw["number"]
                if self.bench is None:
                    raise RuntimeError("the measurement firmware's request block is not confirmed on the board")
                limit = br.REQ_TIMEOUT_S[n]
                prog = lambda el, d: setattr(self, "job_progress", {
                    "text": "%s: %d s (board: %s)" % (br.REQ_TEXT[n], el, br.APP_STATE.get(d["app_state"], "?")),
                    "fraction": min(0.95, el / limit)})
                self.job_progress = {"text": "%s: request sent" % br.REQ_TEXT[n], "fraction": 0.02}
                d = br.request(self.link, self.bench[0], n, progress=prog)
                self._publish_bench(d, self._slow_refresh())
                self.job_result = {"job": name, "ok": True, "number": n, "values": d}
            elif name == "sim_flash":
                if not self.simulated:
                    raise RuntimeError("the app never flashes a real board; use the kit's program")
                self.board.flash(kw["image"])        # the kit checks the file, then the simulated board switches
                self.job_result = {"job": name, "ok": True, "values": {"flashed": kw["image"]}}
            else:
                raise RuntimeError("unknown job %s" % name)
        except Exception as e:
            self.job_result = {"job": name, "ok": False, "error": str(e)}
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


def load_hex(path):
    """(base address, bytes) of an Intel HEX file; gaps are 0xFF as in erased flash."""
    mem, base = {}, 0
    with open(path) as f:
        for ln in f:
            ln = ln.strip()
            if not ln.startswith(":"):
                continue
            b = bytes.fromhex(ln[1:])
            n, addr, typ, data = b[0], (b[1] << 8) | b[2], b[3], b[4:4 + b[0]]
            if typ == 0:
                for i, v in enumerate(data):
                    mem[base + addr + i] = v
            elif typ == 4:
                base = ((data[0] << 8) | data[1]) << 16
            elif typ == 2:
                base = ((data[0] << 8) | data[1]) << 4
    if not mem:
        raise ValueError("no data in %s" % path)
    lo, hi = min(mem), max(mem)
    out = bytearray(b"\xff" * (hi - lo + 1))
    for a, v in mem.items():
        out[a - lo] = v
    return lo, bytes(out)


def find_log_window(blob, base, min_lines=5):
    """(address, size) of the densest stretch of '[   ms] text' lines in a RAM image, or None."""
    starts = [m.start() for m in LOG_LINE.finditer(blob)]
    if len(starts) < min_lines:
        return None
    best, j = (0, 0), 0
    for i, s in enumerate(starts):
        while starts[j] < s - 0x2000:
            j += 1
        if i - j + 1 > best[0]:
            best = (i - j + 1, j)
    count, j0 = best
    if count < min_lines:
        return None
    first = starts[j0]
    a = max(0, first - 0x200)
    return base + a, min(LOG_WINDOW, len(blob) - a)


def parse_ring(raw):
    """Complete log lines of a ring buffer read as it is, in time order (the ring may have wrapped)."""
    text = raw.decode("ascii", "replace")
    out, seen = [], set()
    for m in re.finditer(r"\[\s*(\d{1,10})\] ([ -~]*)\r?\n", text):
        key = (int(m.group(1)), m.group(2))
        if key not in seen:
            seen.add(key)
            out.append(key)
    out.sort(key=lambda x: x[0])
    return out


def diagnosis_advice(d, kit, fw_images=None):
    """Plain advice for the board page. Never suggests flashing."""
    flash = d.get("flash")
    files = kit.manifest["images"]
    if fw_images and flash in fw_images:
        im = fw_images[flash]
        blk = d.get("bench_block") or "not read"
        return ("Flash holds %s (%s), the file in Board1_flashed_firmware_2026-11-30. Its status block does not "
                "answer yet: %s. After a reset it answers within about 1 s; if it stays silent, the firmware is "
                "stopped (switch the supply off and on with the hands off the buttons, then read again)."
                % (im["file"].split(" (")[0], im["version"], blk))
    if flash in files:
        name = files[flash]["file"]
        f = d.get("ram_fields", {}).get(flash)
        if f and not any(r[1].startswith("answers") for r in d["ram"]):
            why = []
            if f["sysclk_hz"] != 200000000 or f["hclk_hz"] != 100000000:
                why.append("clocks %.0f / %.0f MHz instead of 200 / 100 MHz" % (f["sysclk_hz"] / 1e6, f["hclk_hz"] / 1e6))
            if not f["hse_ready"]:
                why.append("the external crystal is not running")
            running = f.get("uptime_later_s") is not None and f["uptime_later_s"] > f["uptime_s"]
            if not running:
                why.append("its up time does not count (the firmware is stopped)")
            return ("Flash holds the kit's %s and the processor answers (device 0x450), but the kit's identity check "
                    "fails: %s. Its values are shown for reading only; the E7 test stays blocked. Write this down for "
                    "the team (E6 checks the clocks and the crystal)." % (name, "; ".join(why) or "a field differs"))
        if files[flash].get("vars") and not any(r[1].startswith("answers") for r in d["ram"]):
            return ("Flash holds the kit's %s, but its RAM does not answer as that firmware: it may not be running "
                    "(bootloader after RECORD and MARK held at power-up, or a stop). Switch the supply off and on with "
                    "the hands off the buttons, then read again." % name)
        if d.get("log_at"):
            return "Flash holds the kit's %s. Its log was found in RAM and is read from there." % name
        return "Flash holds the kit's %s." % name
    if flash == "empty":
        return "The flash is empty: no firmware runs on the board."
    if d.get("log_at"):
        return ("The board runs a firmware that is not in the kit (version text %s). The app does not know its "
                "memory layout, so the bring-up values are not shown. Its log was found in RAM: the screen events and "
                "self-test rows are read from there." % (d.get("version") or "not found"))
    return ("The board runs a firmware that is not in the kit (version text %s). The app does not know its memory "
            "layout, and no log was found in RAM." % (d.get("version") or "not found"))


EVENT_PREFIXES = ("ui: ", "record ", "recording ", "app: record", "app: scanner", "selftest ", "swd selftest ",
                  "rec: session", "rec: stop", "rec: error", "bench: request", "no acquisition data", "sample clock fault",
                  "low battery", "board ")


def screen_events(log_text, kit, n=12):
    """Screen, recording and self-test lines of the firmware log: newest first, at most n."""
    out = [(ms, msg) for ms, msg in kit.rb.log_lines(log_text or "") if msg.startswith(EVENT_PREFIXES)]
    return out[-n:][::-1]


def _start_rc(msg):
    """rc of a 'ui: start <carrier> rc <n>' line, or None."""
    if not msg.startswith("ui: start ") or " rc " not in msg:
        return None
    try:
        return int(msg.rsplit(" rc ", 1)[1].split()[0])
    except ValueError:
        return None


def screen_state_from_log(log_text, kit, now_ms=None, refused_s=20.0):
    """RECORDING / RUN ENDED / SCANNER MODE / NOT STARTED ... / None from the newest lines of the log.
    A refused start is shown for refused_s seconds of board time only (now_ms: the board's clock in ms;
    without it the newest log line stands for now)."""
    lines = [(ms, msg) for ms, msg in kit.rb.log_lines(log_text or "") if msg.startswith(EVENT_PREFIXES)]
    if not lines:
        return None
    now = now_ms if now_ms is not None else lines[-1][0]
    for i in range(len(lines) - 1, -1, -1):
        ms, msg = lines[i]
        rc = _start_rc(msg)
        if rc is not None and rc != 0 or msg.startswith("app: record start refused"):
            if now - ms > refused_s * 1000.0:
                return None
            recent = " ".join(m for _t, m in lines[max(0, i - 3):i + 1])
            if "not in this image" in recent:
                return "NOT STARTED: no recorder in this firmware"
            return "NOT STARTED (rc %s)" % rc if rc is not None else "NOT STARTED"
        if msg.startswith("ui: scanner mode on"):
            return "SCANNER MODE"
        if msg.startswith("ui: scanner mode off"):
            return None
        if msg.startswith("record stop") or msg.startswith("ui: stop"):
            return "RUN ENDED"
        if msg.startswith("record start:") or rc == 0:
            return "RECORDING"
    return None
