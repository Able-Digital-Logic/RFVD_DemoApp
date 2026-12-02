"""Access to an RFVD board from the PC, standard library only.

Two ways in:
  - the ST-LINK on the J901 pads, through STM32_Programmer_CLI (installed with STM32CubeProgrammer):
    read and write the bring-up variables of a running board ("hot plug", no reset), and program
    a firmware file after its checksum has been compared with the kit's list;
  - a simulated board (--sim, or RFVD_SIM=1) for rehearsal and for the tool's own tests.

Nothing here has talked to a real board yet. Every call returns what it read; nothing is assumed.
"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tempfile
import time

CLI_PLACES = [
    r"C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe",
    r"C:\Program Files (x86)\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe",
]

# ---------------------------------------------------------------- variable layouts (firmware source: src/bringup/*.c)
G3A = "<15I"
G3A_NAMES = ["sysclk_hz", "hclk_hz", "dev_rev", "reset_cause", "hse_ready", "hsi_on", "csi_on", "lse_on", "lse_ready",
             "lse_drive", "rtc_seconds", "uptime_s", "uid0", "uid1", "uid2"]
G3B = "<IIiIIIIIiIIIIIIIIIiiIIIiIIiII"
G3B_NAMES = ["request", "last_request", "last_rc", "requests_done", "mode", "buck_pg_pin", "ldo_en_pin", "buck_sync_pin",
             "handover_result", "handover_ok", "handover_fail", "both_enabled_us", "overlap_us", "pg_edge_us", "total_us",
             "pg_faults", "charger_started", "charge_allowed", "charger_init_rc", "charger_read_rc", "vbat_mv", "vsys_mv",
             "vbus_mv", "ibat_ma", "chg_stat", "charger_faults", "tmp117_centi_c", "tmp117_ok", "v5a_mv"]
G3C = "<IIiII" "iI8s" "iIIII48s" "iIIII48s" "I" "III" "iI" "I" "Q" "iIIIII48s" "i" "6I" "4x"
G3C_NAMES = ["request", "last_request", "last_rc", "requests_done", "last_ms",
             "psram_init_rc", "psram_ready", "psram_id",
             "psram_test_rc", "psram_test_result", "psram_test_ms", "psram_test_pass", "psram_test_fail", "psram_test_text",
             "psram_full_rc", "psram_full_result", "psram_full_ms", "psram_full_pass", "psram_full_fail", "psram_full_text",
             "psram_max_burst_us", "sd_started", "sd_state", "sd_cd_pin", "sd_mount_rc", "sd_mount_ms", "sd_sectors",
             "sd_free_bytes", "sd_test_rc", "sd_test_result", "sd_test_ms", "sd_test_pass", "sd_test_warn", "sd_test_fail",
             "sd_test_text", "sd_unmount_rc", "acmd41_arg_requested", "acmd41_arg_sent", "acmd41_calls", "acmd41_ocr",
             "acmd41_err", "acmd41_inits"]
LAYOUT = {"g_bringup_3a": (G3A, G3A_NAMES), "g_bringup_3b": (G3B, G3B_NAMES), "g_bringup_3c": (G3C, G3C_NAMES)}
assert struct.calcsize(G3A) == 0x3C and struct.calcsize(G3B) == 0x74 and struct.calcsize(G3C) == 0x138

ERR_TEXT = {0: "done", -1: "general error", -2: "time-out", -3: "busy", -4: "bad parameter", -5: "no device", -6: "check failed",
            -7: "full", -8: "input/output error", -9: "refused in this state", -10: "out of range", -11: "no calibration"}
MODE_TEXT = {0: "start-up (linear regulator)", 1: "RECORD (linear regulator)", 2: "SCREEN (switching regulator)", 3: "changing"}
SD_TEXT = {0: "no card", 1: "card present", 2: "mounted", 3: "error", 4: "safe to remove"}
RESULT_TEXT = {0: "not run", 1: "PASS", 2: "WARN", 3: "FAIL"}
RESET_TEXT = {0: "power-on", 1: "reset pin", 2: "software", 3: "watchdog", 4: "brown-out"}


class BoardError(Exception):
    pass


def looks_like_log(text):
    """Firmware log lines start with '[ millis] '. A wrong address gives binary noise instead."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    good = sum(1 for ln in lines if ln.startswith("[") and "] " in ln[:12])
    printable = sum(1 for ch in text if 32 <= ord(ch) < 127 or ch in "\r\n\t")
    return good >= 0.6 * len(lines) and printable >= 0.95 * len(text)


def log_lines(text):
    """[(milliseconds, message)] of a firmware log."""
    out = []
    for ln in text.splitlines():
        if ln.startswith("[") and "]" in ln[:12]:
            try:
                out.append((int(ln[1:ln.index("]")]), ln[ln.index("]") + 1:].strip()))
            except ValueError:
                pass
    return out


def parse_selftest(text):
    """Rows of the most recent self-test in a firmware log: {name: (result 0..3, detail)}.
    The UI logs each row as 'selftest <name>: <result> <detail>' (src/ui/ui.c)."""
    rows, order = {}, []
    for ms, msg in log_lines(text):
        if not msg.startswith("selftest "):
            continue
        body = msg[len("selftest "):]
        if ": " not in body:
            continue
        name, rest = body.split(": ", 1)
        parts = rest.split(" ", 1)
        try:
            res = int(parts[0])
        except ValueError:
            continue
        if name == "POWER" and name in rows:              # a new run starts with the POWER row
            rows, order = {}, []
        rows[name] = (res, parts[1] if len(parts) > 1 else "")
        order.append(name)
    return rows


def decode(name, raw):
    fmt, names = LAYOUT[name]
    if len(raw) != struct.calcsize(fmt):
        raise BoardError("%s: got %d bytes, expected %d" % (name, len(raw), struct.calcsize(fmt)))
    d = dict(zip(names, struct.unpack(fmt, raw)))
    for k, v in list(d.items()):
        if isinstance(v, bytes):
            d[k] = v.hex() if k == "psram_id" else v.split(b"\0")[0].decode("ascii", "replace")
    if name == "g_bringup_3a":
        d["uid"] = "%08X%08X%08X" % (d["uid0"], d["uid1"], d["uid2"])
    return d


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(fw_dir):
    """firmware/manifest.json lists every image the kit allows: file, sha256, variable addresses."""
    p = os.path.join(fw_dir, "manifest.json")
    if not os.path.exists(p):
        raise BoardError("firmware list not found: %s" % p)
    with open(p, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- real board through the ST-LINK
class StLink:
    kind = "stlink"

    def __init__(self, cli=None, freq_khz=1000, log=None):
        self.cli = cli or find_cli()
        self.freq = freq_khz
        self.log = log

    def _run(self, args, timeout=120):
        cmd = [self.cli] + args
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        except FileNotFoundError:
            raise BoardError("STM32_Programmer_CLI not found. Install STM32CubeProgrammer, or pass --cli <path>.")
        except subprocess.TimeoutExpired:
            raise BoardError("the programmer did not answer within %d s" % timeout)
        out = (p.stdout or "") + (p.stderr or "")
        if self.log:
            self.log("$ " + " ".join(cmd) + "\n" + out)
        return p.returncode, out

    @staticmethod
    def _problem(out):
        bad = [ln.strip() for ln in out.splitlines() if "error" in ln.lower() or "no stm32 target" in ln.lower() or "no st-link" in ln.lower()]
        return "; ".join(bad[:3])

    def read(self, addr, size):
        """Read memory from the running board without resetting it. Three ways are tried, because the
        command-line tool's read options could not be tried on hardware before this kit went out:
        upload to a file, 32-bit words as text, bytes as text."""
        conn = ["-c", "port=SWD", "mode=HOTPLUG", "freq=%d" % self.freq]
        tmp = os.path.join(tempfile.gettempdir(), "rfvd_read_%d.bin" % os.getpid())
        if os.path.exists(tmp):
            os.remove(tmp)
        seen = ""
        rc, out = self._run(conn + ["-u", "0x%08X" % addr, "0x%X" % size, tmp])
        seen += out
        if os.path.exists(tmp):
            with open(tmp, "rb") as f:
                data = f.read()
            os.remove(tmp)
            if len(data) >= size:
                return data[:size]
        if not self._no_target(out):
            rc, out = self._run(conn + ["-r32", "0x%08X" % addr, "0x%X" % size])
            seen += out
            data = self._parse_dump(out, addr, 8)
            if len(data) >= size:
                return data[:size]
            rc, out = self._run(conn + ["-r8", "0x%08X" % addr, "0x%X" % size])
            seen += out
            data = self._parse_dump(out, addr, 2)
            if len(data) >= size:
                return data[:size]
        raise BoardError("could not read the board: %s" % (self._problem(seen) or "the programmer returned no data"))

    @staticmethod
    def _no_target(out):
        low = out.lower()
        return "no stm32 target" in low or "no st-link" in low or "no debug probe" in low or "unable to get core id" in low

    @staticmethod
    def _parse_dump(out, addr, digits):
        """Lines such as '0x24004804 : 0BEBC200 05F5E100' (digits = 8) or '0x24004804 : 00 C2 EB 0B' (digits = 2)."""
        rows = {}
        for ln in out.splitlines():
            if ":" not in ln:
                continue
            head, tail = ln.split(":", 1)
            head = head.strip().lower()
            if not head.startswith("0x"):
                continue
            try:
                a = int(head, 16)
            except ValueError:
                continue
            toks = tail.split()
            if not toks or any(len(k) != digits or any(c not in "0123456789abcdefABCDEF" for c in k) for k in toks):
                continue
            if digits == 8:
                rows[a] = b"".join(struct.pack("<I", int(k, 16)) for k in toks)
            else:
                rows[a] = bytes(int(k, 16) for k in toks)
        data, nxt = b"", addr
        for a in sorted(rows):
            if a != nxt:
                if a < nxt:
                    continue
                break
            data += rows[a]
            nxt = a + len(rows[a])
        return data

    def write32(self, addr, value):
        rc, out = self._run(["-c", "port=SWD", "mode=HOTPLUG", "freq=%d" % self.freq, "-w32", "0x%08X" % addr, "0x%08X" % (value & 0xFFFFFFFF)])
        prob = self._problem(out)
        if rc != 0 or prob:
            raise BoardError("could not write to the board: %s" % (prob or "programmer returned %d" % rc))

    def flash(self, hex_path):
        """Program and verify a file, then let the board start. Connects under reset. The caller checks
        afterwards that the new firmware answers; that check, not a message text, is the proof."""
        rc, out = self._run(["-c", "port=SWD", "mode=UR", "reset=HWrst", "freq=%d" % self.freq, "-w", hex_path, "-v", "-rst"], timeout=300)
        prob = self._problem(out)
        if rc != 0 or prob:
            raise BoardError("programming did not finish cleanly: %s" % (prob or "programmer returned %d" % rc))
        return out

    def help_text(self):
        rc, out = self._run(["--help"], timeout=30)
        return out


def find_cli():
    env = os.environ.get("RFVD_STM32_CLI")
    if env and os.path.exists(env):
        return env
    for p in CLI_PLACES:
        if os.path.exists(p):
            return p
    w = shutil.which("STM32_Programmer_CLI") or shutil.which("STM32_Programmer_CLI.exe")
    if w:
        return w
    return "STM32_Programmer_CLI"


# ---------------------------------------------------------------- simulated board
class SimBoard:
    """Stands in for a board. It answers like the bring-up images are written to answer, with
    figures of a healthy board, so that the experiments can be rehearsed without hardware."""
    kind = "sim"

    def __init__(self, manifest, image="bench", uid=(0x00360028, 0x3133510B, 0x34383934), faults=()):
        self.man = manifest
        self.image = image
        self.t0 = time.time()
        self.faults = set(faults)
        self.uid = uid
        self.b = dict(zip(G3B_NAMES, [0] * len(G3B_NAMES)))
        self.c = dict(zip(G3C_NAMES, [0] * len(G3C_NAMES)))
        self._boot()

    def sim_event(self, what):
        """Things an operator does on the real screen, for rehearsals."""
        ms = int((time.time() - self.t0) * 1000) + 5000
        if what == "selftest" and self.image.startswith("measure"):
            ad = "A -1098 B 255 X 1mV crc ok"
            res = 1
            if "adc_rearm" in self.faults and self.image == "measure":
                ad, res = "re-arm -2 0x000", 3
            if "adc_crc" in self.faults and self.image != "measure_nocrc":
                ad, res = "hw crc -6 0x008", 3
            sd = "no card or no FAT/exFAT" if "no_card" in self.faults or not getattr(self, "card_in", False) else "W 9.6 R 11.4 MB/s C10"
            rows = [("POWER", 2, "LDO ok buck skipped 5VA 4.99"), ("TEMPS", 1, "TMP117 24.12C SHT40 23.8C 41%RH"),
                    ("BQ25798", 1, "ID 0x19 7396mV pack 24.0C TJ 27C"), ("PSRAM", 1, "ID 0D/5D 12K OK 9.8 MB/s max 9us"),
                    ("SD", 3 if sd.startswith("no card") else 1, sd), ("AD7380", res, ad),
                    ("MCU ADC", 1, "EREF 1099 ENV +1 mV sd 1.2 V+ 3000"), ("ST7789", 1, "init OK, FAULT_N high, no readback"),
                    ("FT5426 touch", 1, "ID 0x54 FW 0x01 VEN 0x79")]
            for i, (n, r, d) in enumerate(rows):
                self.extra_log.append("[%7d] selftest %s: %d %s" % (ms + i, n, r, d))
        elif what == "card_in":
            self.card_in = True
            self.extra_log.append("[%7d] sd: card inserted" % ms)
            self.extra_log.append("[%7d] sd: mounted 30436 MB exFAT, class 10" % (ms + 180))
        elif what == "record":
            self.extra_log.append("[%7d] record start: 1.5 T 63.87 MHz" % ms)
            self.extra_log.append("[%7d] record stop: rc 0" % (ms + 20000))

    def _boot(self):
        self.t0 = time.time()
        self.extra_log = []
        self.b.update(mode=0, buck_pg_pin=0, ldo_en_pin=1, buck_sync_pin=0, tmp117_centi_c=2412, tmp117_ok=1, v5a_mv=4987,
                      charger_started=0, charge_allowed=0, vbat_mv=0, vsys_mv=0, vbus_mv=0, ibat_ma=0)
        for k in self.c:
            self.c[k] = b"" if k.endswith("_text") or k == "psram_id" else 0
        self.c["sd_cd_pin"] = 0xFFFFFFFF
        if self.image == "bench":
            self._charger_start()

    def _charger_start(self):
        ok = "charger_dead" not in self.faults
        self.b.update(charger_started=1, charger_init_rc=0 if ok else -5, charger_read_rc=0 if ok else -7,
                      vbat_mv=7396 if ok else 0, vsys_mv=7401 if ok else 0, chg_stat=0)

    def _vars(self):
        return self.man["images"][self.image].get("vars") or {}

    def _pack(self, name):
        fmt, names = LAYOUT[name]
        if name == "g_bringup_3a":
            up = int(time.time() - self.t0)
            lse = 0 if "no_lse" in self.faults else 1
            vals = [200000000, 100000000, 0x20036450, 0, 1, 0, 0, lse, lse, 3, (up if lse else 0) + 1000, up, self.uid[0], self.uid[1], self.uid[2]]
        else:
            src = self.b if name == "g_bringup_3b" else self.c
            vals = []
            for n in names:
                v = src[n]
                if n == "psram_id":
                    v = v if isinstance(v, bytes) and len(v) == 8 else b"\0" * 8
                elif n.endswith("_text"):
                    v = v if isinstance(v, bytes) else str(v).encode("ascii")
                vals.append(v)
        return struct.pack(fmt, *vals)

    def read(self, addr, size):
        if "dead" in self.faults:
            raise BoardError("could not read the board: Error: No STM32 target found!")
        blob = {}
        for name, (a, n) in ((k, (int(v[0], 16), int(v[1], 16))) for k, v in self._vars().items()):
            raw = self._pack(name)
            for i in range(n):
                blob[a + i] = raw[i]
        lg = self.man["images"][self.image].get("log")
        if lg:
            head = "[      3] reset: power-on\n[      5] image %s: simulated board\n[    214] power: PM_BOOT, LDO on, buck off\n" % self.image
            if self.image.startswith("measure") or self.image == "bench":
                head += "[    230] ui: bench display mode: +3V3_D stays on the LDO, the buck is never started\n"
            if self.image.startswith("measure"):
                head += "[    262] init cal_store failed: -11\n"                   # a board with no calibration record yet: expected
            text = (head + "".join(ln + "\n" for ln in getattr(self, "extra_log", []))).encode("ascii")
            ba, ha = int(lg["buf"][0], 16), int(lg["head"], 16)
            for i, ch in enumerate(text):
                blob[ba + i] = ch
            for i, ch in enumerate(struct.pack("<I", len(text))):
                blob[ha + i] = ch
        return bytes(blob.get(addr + i, 0) for i in range(size))

    def write32(self, addr, value):
        v = {k: int(x[0], 16) for k, x in self._vars().items()}
        if addr == v.get("g_bringup_3b"):
            self._req_b(value)
        elif addr == v.get("g_bringup_3c"):
            self._req_c(value)
        else:
            raise BoardError("simulated board: nothing writable at 0x%08X" % addr)

    def _req_b(self, r):
        b = self.b
        rc = 0
        if r in (1, 2):
            rc = -9 if self.image == "bench" else 0
        elif r == 3:
            self._charger_start()
        elif r == 4:
            b["charge_allowed"] = 1
        elif r == 5:
            b["charge_allowed"] = 0
        else:
            rc = -4
        b.update(request=0, last_request=r, last_rc=rc, requests_done=b["requests_done"] + 1)

    def _req_c(self, r):
        c = self.c
        rc = 0
        if "reset_in_req" in self.faults and r == 4:          # a watchdog reset while the request runs
            self._boot()
            return
        if r == 1:
            c.update(psram_init_rc=0, psram_ready=1, psram_id=bytes([0x0D, 0x5D, 0x52, 0xA2, 0x64, 0x31, 0x91, 0x31]))
        elif r == 2:
            c.update(psram_ready=1, psram_id=bytes([0x0D, 0x5D, 0x52, 0xA2, 0x64, 0x31, 0x91, 0x31]), psram_test_rc=0, psram_test_result=1,
                     psram_test_ms=3, psram_test_pass=c["psram_test_pass"] + 1, psram_test_text=b"ID 0D/5D 3x4K OK 3 ms")
        elif r == 3:
            bad = "psram_bad" in self.faults
            c.update(psram_ready=1, psram_full_rc=0, psram_full_result=3 if bad else 1, psram_full_ms=2840,
                     psram_full_pass=c["psram_full_pass"] + (0 if bad else 1), psram_full_fail=c["psram_full_fail"] + (1 if bad else 0),
                     psram_full_text=b"8 MiB x2 FAIL at 0x3A1F00" if bad else b"8 MiB x2 OK 2840 ms max 9 us", psram_max_burst_us=9)
        elif r == 4:
            card = "no_card" not in self.faults
            c.update(sd_started=1, sd_cd_pin=0 if card else 1, sd_state=2 if card else 0, sd_mount_rc=0 if card else -5, sd_mount_ms=212,
                     sd_sectors=62333952 if card else 0, sd_free_bytes=31902400512 if card else 0, acmd41_arg_requested=0xC1100000,
                     acmd41_arg_sent=0xC0100000, acmd41_calls=3 if card else 0, acmd41_ocr=0xC0FF8000 if card else 0, acmd41_inits=1 if card else 0)
            rc = 0 if card else -5
        elif r == 5:
            if not c["sd_started"]:
                rc = -9
            else:
                slow = "slow_card" in self.faults
                c.update(sd_state=2, sd_test_rc=0, sd_test_result=2 if slow else 1, sd_test_ms=420, sd_test_pass=0 if slow else 1,
                         sd_test_warn=1 if slow else 0, sd_test_text=b"W 4.1 R 11.2 MB/s C10" if slow else b"W 9.6 R 11.4 MB/s C10")
                if "card_fail" in self.faults:                  # the firmware's text when the read-back differs (src/storage/sd_card.c)
                    c.update(sd_test_result=3, sd_test_pass=0, sd_test_fail=1, sd_test_text=b"W 9.6 MB/s VERIFY ERR")
                if "card_ioerr" in self.faults:
                    c.update(sd_test_result=3, sd_test_pass=0, sd_test_fail=1, sd_test_text=b"I/O error FR 1")
        elif r == 6:
            if not c["sd_started"]:
                rc = -9
            else:
                c.update(sd_state=4, sd_unmount_rc=0)
        else:
            rc = -4
        c.update(request=0, last_request=r, last_rc=rc, requests_done=c["requests_done"] + 1, last_ms=3 if r != 3 else 2840)

    def flash(self, hex_path):
        name = os.path.basename(hex_path)
        for key, im in self.man["images"].items():
            if im["file"] == name:
                self.image = key
                self._boot()
                return "simulated: %s programmed and verified" % name
        raise BoardError("simulated board: unknown file %s" % name)


# ---------------------------------------------------------------- what the experiments call
class Board:
    """Checks before every access that the board runs the image the caller expects: the addresses
    of the bring-up variables differ between images, and a write to a wrong address must not happen."""

    def __init__(self, link, manifest, fw_dir):
        self.link, self.man, self.fw_dir = link, manifest, fw_dir

    def _span(self, image):
        v = self.man["images"][image].get("vars") or {}
        if "g_bringup_3a" not in v:
            return None
        items = sorted((int(a, 16), int(n, 16), name) for name, (a, n) in v.items())
        return items[0][0], items[-1][0] + items[-1][1] - items[0][0], items

    @staticmethod
    def _is_ours(d):
        return d["sysclk_hz"] == 200000000 and d["hclk_hz"] == 100000000 and (d["dev_rev"] & 0xFFF) == 0x450 and d["hse_ready"] == 1

    def snapshot(self, image, strict=True):
        """All bring-up variables of `image` in one read. Raises if the board does not run that image."""
        sp = self._span(image)
        if sp is None:
            raise BoardError("the image '%s' has no bring-up variables to read" % image)
        base, size, items = sp
        raw = self.link.read(base, size)
        out = {name: decode(name, raw[a - base:a - base + n]) for a, n, name in items}
        a = out["g_bringup_3a"]
        if not strict and (a["dev_rev"] & 0xFFF) == 0x450:      # read-only use: the device ID is enough, the other fields are then judged one by one
            return out
        if not self._is_ours(out["g_bringup_3a"]):
            raise BoardError("the board does not answer as the '%s' firmware (clock and device fields do not match). "
                             "Is the right file on the board, and is the supply on? Read: clock %d Hz, device 0x%03X." % (image, a["sysclk_hz"], a["dev_rev"] & 0xFFF))
        return out

    def identify(self):
        """Which kit image is running? Returns (name, variables) or (None, None)."""
        for key in self.man["images"]:
            if self._span(key) is None:
                continue
            try:
                return key, self.snapshot(key)
            except BoardError as e:
                if "does not answer as" not in str(e):
                    raise
        return None, None

    def request(self, image, name, number, wait_s=1.0, timeout_s=30.0, progress=None):
        """Writes a request number into a bring-up variable of the image that is confirmed to be running,
        waits until the firmware has taken it, and returns all variables."""
        snap = self.snapshot(image)                       # identity check happens here
        before = snap[name]
        snap0_uptime = snap["g_bringup_3a"]["uptime_s"]
        if before["request"] != 0:
            raise BoardError("the board is still busy with request %d" % before["request"])
        addr = int(self.man["images"][image]["vars"][name][0], 16)
        self.link.write32(addr, number)
        t0 = time.time()
        while True:
            time.sleep(wait_s if self.link.kind != "sim" else 0.0)
            snap = self.snapshot(image)
            d = snap[name]
            if d["requests_done"] < before["requests_done"] or snap["g_bringup_3a"]["uptime_s"] + 2 < snap0_uptime:
                raise BoardError("the board restarted while it worked on request %d" % number)
            if d["request"] == 0 and d["requests_done"] == before["requests_done"] + 1 and d["last_request"] == number:
                return snap
            if d["request"] == 0 and d["requests_done"] != before["requests_done"]:
                raise BoardError("the board reports request %d as its last one, not request %d" % (d["last_request"], number))
            if progress:
                progress(time.time() - t0)
            if time.time() - t0 > timeout_s:
                raise BoardError("request %d was not finished after %d s (the request field reads %d)" % (number, timeout_s, d["request"]))

    def read_log_any(self):
        """(image, text) of the first kit image whose log address holds log text. The three measurement
        images share one address, so the first of them is named; the board record knows which was loaded."""
        seen = set()
        for key, im in self.man["images"].items():
            lg = im.get("log")
            if not lg or (lg["buf"][0], lg["head"]) in seen:
                continue
            seen.add((lg["buf"][0], lg["head"]))
            text = self.read_log(key)
            if looks_like_log(text):
                return key, text
        return None, ""

    def read_log(self, image):
        """The firmware's own log text (the last 8 KiB), read from memory. Works with every kit image."""
        lg = self.man["images"][image].get("log")
        if not lg:
            return ""
        buf_a, buf_n, head_a = int(lg["buf"][0], 16), int(lg["buf"][1], 16), int(lg["head"], 16)
        head = struct.unpack("<I", self.link.read(head_a, 4))[0]
        raw = self.link.read(buf_a, buf_n)
        if head >= buf_n:
            raw = raw[head % buf_n:] + raw[:head % buf_n]
        else:
            raw = raw[:head]
        return raw.decode("ascii", "replace")

    def flash(self, image):
        im = self.man["images"][image]
        path = os.path.join(self.fw_dir, im["file"])
        if not os.path.exists(path):
            raise BoardError("file missing: %s" % path)
        got = sha256_of(path)
        if got.lower() != im["sha256"].lower():
            raise BoardError("checksum of %s does not match the kit's list. The file is not flashed." % im["file"])
        return self.link.flash(path)
