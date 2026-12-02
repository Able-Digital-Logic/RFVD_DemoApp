#!/usr/bin/env python3
"""rfvd_lab - bench companion for the RFVD SENSOR-D Rev A bring-up experiments.

It asks for each reading of an experiment card, says at once whether the reading passes, keeps
the record of each board, talks to the board through the ST-LINK where a card says so, and
writes a report with figures for the presentation.

  py rfvd_lab.py                 show where board 1 stands and what comes next
  py rfvd_lab.py E3              run experiment E3
  py rfvd_lab.py status          the list of experiments and their results
  py rfvd_lab.py report          write the report (HTML, figures, readings.csv)
  py rfvd_lab.py bundle          one zip file to send when something went wrong
  py rfvd_lab.py log             read the firmware's own log from the board
  py rfvd_lab.py flash bench     put the bench firmware back on the board
  py rfvd_lab.py check           check this kit and this PC before the first experiment
  py rfvd_lab.py volts           convert a recording to volts with the board's calibration (after E13)
  py rfvd_lab.py summary         both boards side by side: results and the values worked out (HTML and CSV)
  py rfvd_lab.py --board 2 E1    work on board 2
  py rfvd_lab.py --sim E6        rehearse with a simulated board (results are marked SIMULATED)

Python 3.8 or newer, standard library only. Nothing in this program has been run against a real board.
"""
import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import rfvd_board as rb                                        # noqa: E402
import rfvd_report                                             # noqa: E402
from rfvd_core import (NOTE, PASS, STOP, TOOL_VERSION, Asker, ProgramStepError, Store, card_markdown, num, run_experiment)   # noqa: E402
from rfvd_experiments import PART1                             # noqa: E402

try:                                                           # part 2 (RF input, recording, calibration) comes with the second issue of the kit
    from rfvd_experiments2 import PART2                        # noqa: E402
    import rfvd_session as rs                                  # noqa: E402
except ImportError:
    PART2, rs = [], None
ALL = list(PART1) + list(PART2)
BY_ID = {e.id: e for e in ALL}

KIT = os.path.dirname(HERE)
WORD = {PASS: "PASS", NOTE: "PASS, with a note", STOP: "STOP", "incomplete": "not finished", None: "-"}
FW_WORD = {"bench": "the bench firmware", "storage": "the storage test firmware"}


def banner(args, st, out):
    """Before every experiment: whose record is being written. A rehearsal typed without --sim would go into a real record."""
    out("#" * 78)
    if args.sim:
        out("#  REHEARSAL with a simulated board. Nothing typed here reaches the record of a real board.")
    else:
        out("#  REAL BOARD %s. What is typed now goes into the record of board %s." % (st.board, st.board))
        out("#  Only rehearsing? Type q at the first question and start again with --sim.")
        out("#  For the other board add  --board %s  to the command." % ("1" if st.board == "2" else "2"))
    out("#" * 78)


class DumpLink:
    """A memory block read with STM32CubeProgrammer by hand and saved to a file (fallback for E6)."""
    kind = "file"

    def __init__(self, path, base):
        with open(path, "rb") as f:
            self.data, self.base = f.read(), base

    def read(self, addr, size):
        off = addr - self.base
        if off < 0 or off + size > len(self.data):
            raise rb.BoardError("the saved file does not cover address 0x%08X (%d bytes)" % (addr, size))
        return self.data[off:off + size]

    def write32(self, addr, value):
        raise rb.BoardError("a saved memory file cannot be written to")

    def flash(self, path):
        raise rb.BoardError("a saved memory file cannot be programmed")


class Ctx:
    def __init__(self, args, store, asker, out):
        self.args, self.store, self.asker, self.out = args, store, asker, out
        self.fw_dir = os.path.join(KIT, "firmware")
        self.man = rb.load_manifest(self.fw_dir)
        self._board = None
        self.sim = bool(args.sim)
        self._sim_state = os.path.join(store.root, "sim_board.json")

    def need_board(self):
        if self._board is None:
            if self.args.sim:
                image = "bench"
                if os.path.exists(self._sim_state):                 # the simulated board keeps its firmware between program runs
                    with open(self._sim_state) as f:
                        image = json.load(f).get("image", "bench")
                if image not in self.man["images"]:
                    image = "bench"
                link = rb.SimBoard(self.man, image, faults=tuple(f for f in (self.args.sim_fault or "").split(",") if f))
            elif self.args.dump:
                base = int(self.man["images"]["bench"]["vars"]["g_bringup_3a"][0], 16)
                found = [p for p in (self.args.dump, os.path.join(HERE, self.args.dump), os.path.join(KIT, self.args.dump)) if os.path.isfile(p)]
                if not found:
                    raise rb.BoardError("the saved memory file %s was not found. Save it into the folder %s, or give its full path after --dump"
                                        % (self.args.dump, HERE))
                link = DumpLink(found[0], base)
            else:
                memo = os.path.join(self.store.root, "cli_path.txt")
                cli = self.args.cli
                if cli and os.path.exists(cli):
                    with open(memo, "w") as f:                      # typed once, remembered
                        f.write(cli)
                elif not cli and os.path.exists(memo):
                    cli = open(memo).read().strip() or None
                link = rb.StLink(cli=cli, log=self.store.log)
            self._board = rb.Board(link, self.man, self.fw_dir)
        return self._board

    def flash(self, image):
        """Programs a kit firmware and notes in the board's record which one is on the board."""
        r = self.need_board().flash(image)
        self.store.data["image"] = image
        self.store.save()
        if self.sim:
            with open(self._sim_state, "w") as f:
                json.dump({"image": image}, f)
        return r

    def note_image(self, image):
        """Notes in the board's record which firmware is on the board when it was loaded by hand (E4)."""
        self.store.data["image"] = image
        self.store.save()
        if self.sim:
            with open(self._sim_state, "w") as f:
                json.dump({"image": image}, f)

    def faults(self):
        return set(f for f in (self.args.sim_fault or "").split(",") if f)

    # ---- recordings from the microSD card --------------------------------------------------
    def _progress(self, frac):
        sys.stdout.write("\r    reading the recording ... %3d %%" % int(frac * 100))
        if frac >= 1.0:
            sys.stdout.write("\n")
        sys.stdout.flush()

    def card_sessions(self):
        """Asks where the card is (drive letter or folder, remembered) and returns (root, recording folders)."""
        memo = os.path.join(self.store.root, "card_path.txt")
        last = open(memo).read().strip() if os.path.exists(memo) else ""
        while True:
            hint = (" (Enter = %s)" % last) if last else ""
            a = self.asker.line("   > Drive letter of the microSD card in the PC's reader, or a folder%s: " % hint).strip().strip('"') or last
            if a.lower() == "q":
                raise ProgramStepError("stopped by the operator before the recording was read")
            root = (a[0] + ":" + os.sep) if (len(a) in (1, 2) and a[0].isalpha() and a[1:] in ("", ":")) else a
            if not a or not os.path.isdir(root):
                self.out("     %s cannot be opened. Put the card into the reader and type its drive letter, for example E" % (root or "That"))
                continue
            sessions = rs.find_sessions(root)
            if not sessions:
                self.out("     No recording under %s (folder RFVD, then REC). Is this the card from the board?" % root)
                continue
            with open(memo, "w") as f:
                f.write(a)
            return root, sessions

    @staticmethod
    def _rec_key(path):
        size = sum(os.path.getsize(os.path.join(path, n)) for n in os.listdir(path) if n.upper().endswith(".RFV"))
        return "%s/%d" % (os.path.basename(path), size)

    def recording(self, exp_id, sim=None):
        """The recording just made for an experiment, as an rfvd_session.Session. A recording belongs to one experiment:
        one that another experiment has read is never accepted. Rehearsal: `sim` (a function that writes a simulated
        recording into a folder) stands in for the card."""
        if self.sim:
            root = os.path.join(self.store.root, "sim_card")
            shutil.rmtree(root, ignore_errors=True)
            path = os.path.join(root, "RFVD", "REC", "20000101_0001%02d" % (len(self.store.data["runs"]) % 60))
            sim(path)
            self.out("    (rehearsal: a simulated recording stands in for the card)")
        else:
            root, sessions = self.card_sessions()
            read = self.store.data.get("recordings_read", {})
            if isinstance(read, list):                              # a record written by program version 1.1
                read = dict((k, "") for k in read)
            mine = [s for s in sessions if self._rec_key(s) not in read or read[self._rec_key(s)] == exp_id]
            fresh = [s for s in sessions if self._rec_key(s) not in read]
            if not mine:
                raise ProgramStepError("every recording on the card was read for another experiment. Make the recording for %s first. If the recording was made "
                                       "for %s and another experiment read it by mistake: in the folder RFVD/REC on the card add a letter to the name of its "
                                       "folder; it is then listed as new." % (exp_id, exp_id))
            if len(fresh) == 1 and len(mine) == 1:
                path = fresh[0]
            else:
                self.out("    Recordings on the card:")
                for i, s in enumerate(sessions, 1):
                    key = self._rec_key(s)
                    mb = int(key.split("/")[1]) / 1e6
                    tag = "new" if key not in read else "read before for %s" % (read[key] or "an experiment")
                    self.out("     %2d  %-22s %8.1f MB, about %4.0f s   %s" % (i, os.path.basename(s), mb, mb / 3.34, tag))
                self.out("    The names restart at every power-up, so they do not show the order. Choose by length and by 'new'.")
                self.out("    A recording that was made and then not used is listed as new as well. The name is the board's clock time, which starts anew at every "
                         "power-up: of two recordings made without switching the supply off in between, the later name is the later recording (if the board's "
                         "clock runs; E6 says whether it does).")
                while True:
                    a = self.asker.line("   > Number of the recording made for %s: " % exp_id).strip()
                    if a.lower() == "q":
                        raise ProgramStepError("stopped by the operator before the recording was read")
                    if a.isdecimal() and 1 <= int(a) <= len(sessions):
                        path = sessions[int(a) - 1]
                        if path in mine:
                            if fresh and path not in fresh:         # read before, while a new recording is on the card
                                self.out("     Recording %s was read before for %s, and a new recording is on the card. What is typed now must belong to recording %s."
                                         % (a, exp_id, a))
                                if self.asker.line("   > Use recording %s again (y/n): " % a).strip().lower() not in ("y", "yes"):
                                    self.out("     Not used. Choose from the list.")
                                    continue
                            break
                        self.out("     That recording was read for %s. A recording belongs to one experiment. If it was read there by mistake: add a letter to the "
                                 "name of its folder on the card (in RFVD/REC); it is then listed as new." % (read[self._rec_key(path)] or "another experiment"))
                        continue
                    self.out("     Type a number from the list.")
        try:
            sess = rs.Session(path, progress=None if self.asker.script is not None else self._progress)
            chk = sess.check()
        except (ValueError, OSError) as e:
            raise ProgramStepError("the recording %s cannot be read: %s" % (os.path.basename(path), e))
        sess.rec_key = ("rehearsal/%s" % exp_id) if self.sim else self._rec_key(path)       # readings typed for a recording belong to that recording
        uid = sess.meta["board_uid"].replace("-", "")
        known = (self.store.data.get("uid") or "").replace("-", "")
        if known and uid.upper() != known.upper() and not self.sim:
            raise ProgramStepError("this recording was made by another board (serial %s). The record open in this program is board %s (serial %s). "
                                   "Use the card from that board, or start the program with --board for the other one." % (uid, self.store.board, known))
        if not self.sim:
            read = self.store.data.get("recordings_read", {})
            if isinstance(read, list):
                read = dict((k, "") for k in read)
            read[self._rec_key(path)] = exp_id
            self.store.data["recordings_read"] = read
            self.store.save()
        self.out("    Recording %s: %.1f s, %.1f MB" % (os.path.basename(path), chk["seconds"], sess.bytes / 1e6))
        return sess

    def keep_recording(self, sess, exp_id):
        """Copies a recording of moderate size into the board's folder; says what to do with a large one."""
        if self.sim:
            return ""
        dst = os.path.join(self.store.dir, "recordings", "%s_%s" % (exp_id, os.path.basename(sess.path)))
        if sess.bytes > 400e6:
            self.out("    This recording is %.1f GB. Copy its folder from the card into %s yourself and keep it: it is the raw data." % (sess.bytes / 1e9, os.path.dirname(dst)))
            return ""
        n = 2
        while os.path.exists(dst) and self._rec_key(dst).split("/")[1] != self._rec_key(sess.path).split("/")[1]:
            dst = os.path.join(self.store.dir, "recordings", "%s_%s_%d" % (exp_id, os.path.basename(sess.path), n))     # an earlier recording had the same name
            n += 1
        if not os.path.exists(dst):
            self.out("    Copying the recording to the PC ...")
            try:
                shutil.copytree(sess.path, dst)
            except OSError as e:
                self.out("    The copy failed (%s). Keep the card's folder." % e)
                return ""
        return dst

    def sleep(self, seconds):
        link = self.need_board().link
        if link.kind == "sim":
            link.t0 -= seconds
        elif link.kind == "stlink":
            time.sleep(seconds)

    def retry(self, fn, what, tries=8):
        for _ in range(tries):
            try:
                return fn()
            except rb.BoardError as e:
                self.out("    Could not %s: %s" % (what, e))
                self.store.log("retry: %s: %s" % (what, e))
                self.out("    Check: supply on, pogo head flat on J901, ST-LINK plugged into the PC, STM32CubeProgrammer closed.")
                if not self.asker.pause("    Press Enter to try again, or type q to give up: "):
                    break
        raise ProgramStepError("gave up: could not %s" % what)


# ---------------------------------------------------------------- commands
def results_root(args):
    if args.results:
        return args.results
    return os.path.join(KIT, "results_rehearsal" if args.sim else "results")


def current_board(args, root):
    if args.board and str(args.board).strip() not in ("1", "2"):
        raise rb.BoardError("the boards are numbered 1 and 2: use --board 1 or --board 2")
    if args.sim:
        return "SIM"
    if args.board:
        return str(args.board).strip()
    p = os.path.join(root, "current_board.txt")
    if os.path.exists(p):
        return open(p).read().strip() or "1"
    return "1"


def open_store(args):
    root = results_root(args)
    os.makedirs(root, exist_ok=True)
    board = current_board(args, root)
    st = Store(root, board)
    if args.sim:
        st.data["simulated"] = True
    return st


def remember_board(args, st):
    """The board of the last experiment that really started is the one plain commands work on."""
    if not args.sim:
        with open(os.path.join(results_root(args), "current_board.txt"), "w") as f:
            f.write(st.board)


def cmd_status(args, out):
    st = open_store(args)
    if args.board:
        remember_board(args, st)
    out("Board %s%s   record: %s" % (st.board, ("   serial " + st.data["uid"]) if st.data.get("uid") else "", st.path))
    if not args.sim:
        out("(for the other board add  --board %s  to the command)" % ("1" if st.board == "2" else "2"))
    nxt = None
    for e in ALL:
        v = st.verdict(e.id)
        shared = v is None and st.passed(e.id)                 # E0 is done once, on board 1
        if nxt is None and v not in (PASS, NOTE) and not shared:
            nxt = e
        out("  %-3s %-62s %s" % (e.id, e.title, "done once, with board 1" if shared else WORD.get(v, v)))
    if nxt is None:
        out("All experiments of this kit are passed on board %s. Run:  py rfvd_lab.py report" % st.board)
    elif st.verdict(nxt.id) == STOP:
        out("Next: %s stopped. Do not go on to the next experiment. If the hint of the stopped reading names a way to put it right, do that and run %s again; "
            "if not, run:  py rfvd_lab.py bundle   and send the file." % (nxt.id, nxt.id))
    else:
        out("Next: %s  %s.   Run:  py rfvd_lab.py %s" % (nxt.id, nxt.title, nxt.id))
    return 0


def cmd_run(args, out, exp_id):
    exp = BY_ID.get(exp_id.upper())
    if exp is None:
        out("No experiment '%s'. Experiments: %s" % (exp_id, ", ".join(e.id for e in ALL)))
        return 2
    st = open_store(args)
    if st.board == "2" and not args.sim:
        b1 = Store(results_root(args), "1")
        if not all(b1.passed(e) for e in ("E1", "E2", "E3", "E4", "E5")):
            out("Board 2 stays in its bag until board 1 has passed E1 to E5. Board 1 has not.")
            return 2
        if exp.id == "E10" and not b1.passed("E11"):
            out("The measurement firmware is tried on board 1 first: board 2 gets it when board 1 has passed E10 and E11.")
            return 2
    answers = None
    if args.answers:
        with open(args.answers, encoding="utf-8") as f:
            answers = json.load(f)
    asker = Asker(answers, out=out)
    ctx = Ctx(args, st, asker, out)
    have = st.data.get("image")
    if exp.fw and have not in exp.fw and not args.force:
        if have == "storage":
            out("%s cannot start: by the record of board %s the storage test firmware is on the board (an E7 that was not finished). "
                "Run E7 again, or put the bench firmware back with:  py rfvd_lab.py flash bench" % (exp.id, st.board))
        else:
            out("%s needs the measurement firmware on the board, and the record of board %s says it is not (last loaded: %s). Run E10 first."
                % (exp.id, st.board, FW_WORD.get(have, have) or "nothing loaded by this program"))
        return 2
    remember_board(args, st)
    banner(args, st, out)
    run = run_experiment(exp, st, asker, ctx, out=out, force=args.force, order=[e.id for e in ALL])
    if run is None:
        return 2
    return 0 if run["verdict"] in (PASS, NOTE) else 1


def cmd_report(args, out):
    st = open_store(args)
    out("REHEARSAL record (simulated board)." if args.sim else "Record of REAL BOARD %s." % st.board)
    path = rfvd_report.build_report(st, ALL)
    out("Report written: %s" % path)
    out("Figures for slides: %s" % os.path.join(st.dir, "figures"))
    if not args.no_open and os.name == "nt":
        try:
            os.startfile(path)                                 # noqa: S606 (Windows: open in the browser)
        except OSError:
            pass
    return 0


def cmd_log(args, out, quiet=False):
    st = open_store(args)
    ctx = Ctx(args, st, Asker(out=out), out)
    b = ctx.need_board()
    image, _ = b.identify()
    if image is None:
        image, text = b.read_log_any()                     # the measurement firmware has a log and no test variables
        if image is not None and image.startswith("measure") and str(st.data.get("image", "")).startswith("measure"):
            image = st.data["image"]
    else:
        text = b.read_log(image)
    if image is None:
        out("The board does not answer as one of this kit's firmware files, so its log cannot be located.")
        return 1
    os.makedirs(st.dir, exist_ok=True)
    p = os.path.join(st.dir, "firmware_log_%s.txt" % time.strftime("%Y%m%d_%H%M%S"))
    with open(p, "w", encoding="utf-8") as f:
        f.write("firmware: %s\n" % image + text)
    if not quiet:
        out(text)
    out("Firmware log (%d characters, firmware '%s') saved: %s" % (len(text), image, p))
    return 0


def cmd_bundle(args, out):
    st = open_store(args)
    out("REHEARSAL record (simulated board)." if args.sim else "Record of REAL BOARD %s." % st.board)
    asker = Asker(out=out)
    if not args.sim and not args.no_board:
        out("If the board is still powered and running, its own log can be added. Never switch a stopped board on again for this.")
        a = asker.line("Is the board powered now, with the programming head held on J901 (y/n): ").strip().lower()
        if a.startswith("y"):
            try:
                cmd_log(args, out, quiet=True)
            except Exception as e:
                out("The log could not be read (%s). The bundle is made without it." % e)
    rfvd_report.build_report(st, ALL)
    z = rfvd_report.make_bundle(st)
    out("Send this file:  %s" % z)
    out("Add your photos and one sentence on what you saw.")
    return 0


def cmd_flash(args, out, image):
    st = open_store(args)
    ctx = Ctx(args, st, Asker(out=out), out)
    if image not in ctx.man["images"]:
        out("This kit has no firmware '%s'. It has: %s" % (image, ", ".join(ctx.man["images"])))
        return 2
    if not st.passed("E3") and not args.force:
        out("Board %s has not passed E3 (supply rails) yet. Nothing is flashed." % st.board)
        return 2
    if image.startswith("measure") and not st.passed("E10") and not args.force:
        out("The measurement firmware is first loaded by experiment E10. Board %s has not passed E10; nothing is flashed." % st.board)
        return 2
    im = ctx.man["images"][image]
    out("This loads %s onto the board (%d bytes). Supply at 7.4 V with a 0.50 A limit, no USB, pogo head on J901." % (im["file"], im["bytes"]))
    if Asker(out=out).line("Type yes to go on: ").strip().lower() != "yes":
        out("Nothing was done.")
        return 1
    try:
        cur, snap = ctx.need_board().identify()
    except rb.BoardError:
        cur, snap = None, None                                 # no answer yet: the flash below asks to check the connection
    if snap is not None and snap["g_bringup_3b"]["mode"] not in (0, 1):
        out("The board reports the switching regulator on. Nothing is flashed in that state: switch the supply output off and on, then try again.")
        return 1
    try:
        ctx.retry(lambda: ctx.flash(image), "load %s" % im["file"])
        time.sleep(0 if args.sim else 4)
        if im.get("vars"):
            ctx.retry(lambda: ctx.need_board().snapshot(image), "check that it runs")
        else:
            ctx.retry(lambda: need_measure_log(ctx.need_board()), "read the log of the firmware")
    except ProgramStepError as e:
        out(str(e))
        return 1
    out("%s is on the board and running." % im["file"])
    return 0


def need_measure_log(board):
    """The log text of a running measurement firmware; raises BoardError while it cannot be read."""
    image, text = board.read_log_any()
    if image is None or not image.startswith("measure"):
        raise rb.BoardError("the log of the measurement firmware cannot be read")
    return text


def cmd_volts(args, out):
    """Converts a recording to volts at the probe port with the board's calibration (E13)."""
    if rs is None:
        out("This kit has no part 2 tools.")
        return 2
    import csv
    import rfvd_analysis as ra
    import rfvd_experiments2 as e2
    import svgplot as sp
    st = open_store(args)
    cal = st.data.get("calibration")
    if not cal or st.verdict("E13") not in (PASS, NOTE):
        out("Board %s has no calibration that passed (experiment E13: %s). Nothing is converted."
            % (st.board, "not done" if st.verdict("E13") is None else WORD.get(st.verdict("E13"), "not done")))
        return 2
    answers = None
    if args.answers:
        with open(args.answers, encoding="utf-8") as f:
            answers = json.load(f)
    asker = Asker(answers, out=out)
    ctx = Ctx(args, st, asker, out)
    out("%s %s. Calibration of %s, level known from: %s." % ("REHEARSAL, board" if args.sim else "REAL BOARD", st.board, cal["made"][:10], cal["level_known_from"]))
    sess = ctx.recording("a measurement", sim=e2._e14_sim("64", 6.5))
    chk = sess.check()
    if chk["samples"] == 0:
        out("    The recording holds no samples. Nothing is converted.")
        return 1
    label, grp, default = e2.label_of(sess)
    out("    Carrier label in the file (set on the RECORD screen): %s%s" % (label, " (the label a board has after power-up: it was probably not set)" if default else ""))
    while True:
        c = "64" if e2.ask_number(ctx, "   > Carrier that was applied during this recording, in MHz (63.87 or 127.73): ", 60, 130, unit="MHz") < 96 else "128"
        if default or grp is None or grp == c:
            break
        out("     The label in the file says %s; you typed %s." % (label, ra.CARRIERS[c]["name"]))
        if e2.ask_choice(ctx, "   > Convert with the line of %s all the same (y/n): " % ra.CARRIERS[c]["name"], ("y", "n")) == "y":
            break
    k, other = cal["carriers"][c], cal["carriers"]["128" if c == "64" else "64"]
    holds = str(k.get("line_holds_within", ""))
    if holds and not holds.startswith("the firmware"):
        out("    NOTE: the line of this carrier holds within %s." % holds)
    if not chk["ended_with_stop"]:
        out("    NOTE: this recording has no stop mark (supply cut, or ended by an error). Its last second may be missing; read it from the card, not from a copy.")
    flags = ", ".join("%s (%d blocks)" % kv for kv in chk["flag_blocks"].items()) or "none"
    out("    Places where samples are missing: %d.   Damaged blocks: %d.   Fault flags set by the firmware: %s." % (chk["gaps"], len(chk["block_problems"]), flags))
    if chk["block_problems"]:
        out("    NOTE: damaged blocks were left out: %s" % "; ".join(chk["block_problems"][:4]))
    if flags != "none":
        out("    NOTE: the firmware flagged blocks. 'at the hardware ceiling' means the level was above what the board can measure: those stretches are not valid.")
    vb, x_off, pl, conv, drift = e2.volts_of(sess, cal, c, confirm=e2.zero_question(ctx))
    if x_off is not None:
        out("    Zero: the RF-off stretch at the start of the recording (%+.2f mV from the zero of the calibration)." % drift)
    else:
        out("    Zero: that of the calibration, because %s. A zero that has moved since the calibration is then in the result." % e2.no_zero_text(drift))
        out("    NOTE: no value below rests on this recording's own zero. If RF was in fact off during its first 3 s, the board's zero has moved since the calibration "
            "and the values are wrong, most at low levels: run E13 again on the board as it is now.")
    pct = (k["slope_V_per_V"] / other["slope_V_per_V"] - 1.0) * 100.0
    out("    Converted with the line of %s. With the line of %s every level would read about %.0f %% %s: the carrier typed must be the one that was applied."
        % (k["carrier"], other["carrier"], abs(pct), "higher" if pct > 0 else "lower"))
    name = "volts_%s_%s" % (os.path.basename(sess.path), k["carrier"].replace(" ", ""))
    os.makedirs(os.path.join(st.dir, "measurements"), exist_ok=True)
    t, m, lo, hi = rs.decimate(vb, 2000)
    p = os.path.join(st.dir, "measurements", name + ".csv")
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["time_s", "volts_peak_mean", "volts_peak_lowest", "volts_peak_highest", "inside_calibrated_range"])
        w.writerows((a, b_, c_, d_, int(k["valid_from_V"] <= b_ <= k["valid_to_V"])) for a, b_, c_, d_ in zip(t, m, lo, hi))
    series = [dict(name="highest sample of each group", x=t, y=hi, style="line"), dict(name="mean", x=t, y=m, style="line"), dict(name="lowest sample of each group", x=t, y=lo, style="line")]
    note = ("Board %s, line of %s, calibration of %s (level known from: %s). Calibrated from %s to %s V peak. Zero: %s. Converted %s."
            % (st.board, k["carrier"], cal["made"][:10], cal["level_known_from"], num(k["valid_from_V"], 3), num(k["valid_to_V"], 3),
               "start of the recording" if x_off is not None else "calibration", time.strftime("%Y-%m-%d %H:%M")))
    low1 = min(k.get("within_1dB_from_V", k["valid_from_V"]), k["valid_from_V"])       # the line holds within 1 dB from here; within the firmware's rule from valid_from_V
    bands = [(min(0.0, min(lo)), low1, "below the calibrated range: no valid value", "#5b6675")]
    top = [(k["valid_to_V"], "top of the calibrated range: %s V peak" % num(k["valid_to_V"], 3))] if max(hi) > 0.7 * k["valid_to_V"] else []
    svg = sp.xy(series, title="Recording %s, %s" % (os.path.basename(sess.path), k["carrier"]), xlabel="Time from the start of the recording (s)",
                ylabel="RF amplitude at the J702 adapter (V peak)", note=note, bands=bands, hlines=top)
    if st.data.get("simulated"):
        svg = svg.replace("</svg>", rfvd_report.SIM_MARK)
    with open(os.path.join(st.dir, "measurements", name + ".svg"), "w", encoding="utf-8") as fh:
        fh.write(svg)
    out("    Steady stretches (V peak at the J702 adapter):")
    for q in pl:
        v = conv(q["mean"])
        rf_off = x_off is not None and abs(q["mean"] - x_off) < 0.003
        flag = "   RF off" if rf_off else ("" if k["valid_from_V"] <= v <= k["valid_to_V"] else "   below the range of the firmware's rule: the line holds within 1 dB here" if low1 <= v < k["valid_from_V"] else "   OUTSIDE THE CALIBRATED RANGE (%s to %s V): not a valid value" % (num(k["valid_from_V"], 3), num(k["valid_to_V"], 3)))
        if rf_off:
            v = 0.0
        out("      %7.2f s to %7.2f s   %8.4f V%s" % (q["t0"], q["t1"], v, flag))
    out("    Written: %s  and  %s.svg" % (p, name))
    return 0


def cmd_summary(args, out):
    """Both boards side by side: the result of every experiment and the values worked out for each board."""
    import csv
    root = results_root(args)
    boards = [b for b in ("1", "2", "SIM") if os.path.exists(os.path.join(root, "board_%s" % b, "results.json"))]
    if not boards:
        out("No board record yet in %s." % root)
        return 1
    stores = [Store(root, b) for b in boards]
    rows = [["item"] + ["board %s" % b for b in boards], ["serial number (MCU ID)"] + [s.data.get("uid") or "not read yet" for s in stores]]
    for e in ALL:
        cells = []
        for s in stores:
            r = s.latest(e.id)
            cells.append("-" if r is None else "%s (%s)" % (WORD.get(r["verdict"], r["verdict"]), r["started"][:10]))
        rows.append(["%s  %s" % (e.id, e.title)] + cells)
    keys = []
    for s in stores:
        for e in ALL:
            r = s.latest(e.id)
            for k in ((r.get("constants") or {}) if r else {}):
                if (e.id, k) not in keys:
                    keys.append((e.id, k))
    for eid, k in keys:
        cells = []
        for s in stores:
            r = s.latest(eid)
            v = (r.get("constants") or {}).get(k, "") if r else ""
            cells.append(num(v) if isinstance(v, float) else str(v))
        rows.append(["%s: %s" % (eid, k.replace("_", " "))] + cells)
    sim = any(s.data.get("simulated") for s in stores)
    with open(os.path.join(root, "summary.csv"), "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows(rows)
    esc = rfvd_report.esc
    h = ["<!doctype html><html><head><meta charset='utf-8'><title>RFVD boards side by side</title><style>%s</style></head><body>" % rfvd_report.REPORT_CSS,
         "<h1>RFVD SENSOR-D Rev A &middot; the boards side by side</h1>"]
    if sim:
        h.append("<div class='banner'>SIMULATED DATA. Made with the program's simulated board for rehearsal. No number here is a measurement.</div>")
    h.append("<table><tr>%s</tr>" % "".join("<th>%s</th>" % esc(c) for c in rows[0]))
    for r in rows[1:]:
        h.append("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(c) for c in r))
    h.append("</table><p class='small'>Written %s by rfvd_lab %s from the newest finished run of each experiment. The same table is in summary.csv.</p></body></html>"
             % (time.strftime("%Y-%m-%d %H:%M"), TOOL_VERSION))
    p = os.path.join(root, "summary.html")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(h))
    w = max(len(r[0]) for r in rows)
    for r in rows:
        out("  %-*s  %s" % (w, r[0], "   ".join("%-24s" % c for c in r[1:])))
    out("Written: %s  and  summary.csv" % p)
    return 0


def cmd_check(args, out):
    ok = True
    out("rfvd_lab %s, Python %s" % (TOOL_VERSION, sys.version.split()[0]))
    if sys.version_info < (3, 8):
        out("  Python 3.8 or newer is needed.")
        ok = False
    try:
        man = rb.load_manifest(os.path.join(KIT, "firmware"))
        for key, im in man["images"].items():
            p = os.path.join(KIT, "firmware", im["file"])
            good = os.path.exists(p) and rb.sha256_of(p).lower() == im["sha256"].lower()
            out("  firmware %-8s %-20s %s" % (key, im["file"], "checksum correct" if good else "MISSING OR CHANGED: do not use this kit"))
            ok = ok and good
    except rb.BoardError as e:
        out("  " + str(e))
        ok = False
    cli = args.cli or rb.find_cli()
    if os.path.exists(cli):
        out("  ST programmer command-line tool found: %s" % cli)
        try:
            text = rb.StLink(cli=cli).help_text()
            root = results_root(args)
            os.makedirs(root, exist_ok=True)
            with open(os.path.join(root, "st_programmer_help.txt"), "w", encoding="utf-8") as f:
                f.write(text)
            missing = [w for w in ("-w32", "-r32", "hotplug") if w not in text.lower()]
            if missing:
                out("  Its help text does not mention: %s. E6 and E7 may not work with this version; E6 has a by-hand way (see its card)." % ", ".join(missing))
            else:
                out("  It knows the options this program uses.")
        except rb.BoardError as e:
            out("  It did not start: %s" % e)
    else:
        out("  ST programmer command-line tool NOT found. Install STM32CubeProgrammer (st.com). E4, E6, E7, E10 and the commands flash and log need it; E1 to E3 do not.")
    if not ok:
        out("Fix the lines above first.")
    elif os.path.exists(cli):
        out("Kit and PC are ready.")
    else:
        out("The kit's files are correct. Install the ST programmer before E4.")
    return 0 if ok else 1


def cmd_cards(args, out, path):
    which = {"1": PART1, "2": PART2}.get(str(args.part or ""), ALL)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n\n".join(card_markdown(e) for e in which) + "\n")
    out("wrote %s" % path)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, add_help=True)
    ap.add_argument("command", nargs="?", default="status")
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--board", help="board number (1 or 2); remembered until changed")
    ap.add_argument("--sim", action="store_true", help="rehearse with a simulated board; results go to results_rehearsal and are marked SIMULATED")
    ap.add_argument("--sim-fault", help=argparse.SUPPRESS)
    ap.add_argument("--results", help="folder for the records (default: results in the kit)")
    ap.add_argument("--cli", help="path of STM32_Programmer_CLI.exe if it is not in the usual place")
    ap.add_argument("--dump", help="E6 only: a memory file saved by hand with STM32CubeProgrammer (0xB0 bytes from 0x24004804)")
    ap.add_argument("--answers", help=argparse.SUPPRESS)
    ap.add_argument("--force", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-board", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--part", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):            # a console that cannot show a character must not stop an experiment
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    out = print
    if args.sim:                                       # every command hint printed in a rehearsal must stay in the rehearsal
        import re
        hint = re.compile(r"py rfvd_lab\.py (?!--sim)")

        def out(*a):
            print(*[hint.sub("py rfvd_lab.py --sim ", str(x)) for x in a])
    c = args.command
    try:
        if c.upper() in BY_ID:
            return cmd_run(args, out, c)
        if c == "status":
            return cmd_status(args, out)
        if c == "report":
            return cmd_report(args, out)
        if c == "bundle":
            return cmd_bundle(args, out)
        if c == "log":
            return cmd_log(args, out)
        if c == "flash":
            return cmd_flash(args, out, args.arg or "")
        if c == "check":
            return cmd_check(args, out)
        if c == "volts":
            return cmd_volts(args, out)
        if c == "summary":
            return cmd_summary(args, out)
        if c == "cards":
            return cmd_cards(args, out, args.arg or "cards.md")
        out("Unknown command '%s'. Run  py rfvd_lab.py --help" % c)
        return 2
    except (rb.BoardError, ProgramStepError) as e:
        out("Stopped: %s" % e)
        return 1
    except OSError as e:                               # a file that is open in another program, a card that was pulled out
        out("Stopped: a file or folder could not be read or written (%s). If the file is open in another program, close it and try again. "
            "If the kit lies in a deeply nested folder, move it to a short path such as C:\\RFVD_kit: Windows refuses file paths of more than 260 characters." % e)
        return 1
    except (KeyboardInterrupt, EOFError):
        out("\nStopped by the operator.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
