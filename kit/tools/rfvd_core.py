"""Core of rfvd_lab: how an experiment is described, asked, judged, stored and printed.

An experiment is data: a list of steps, and each step may carry readings. The same data makes
  - the printed experiment card (Markdown),
  - the questions the program asks at the bench,
  - the pass / carry on / stop result of every reading,
  - the tables of the report.
So the paper and the program cannot disagree. Standard library only.
"""
import datetime
import json
import math
import os
import re

TOOL_VERSION = "1.5"
FIRST_RUN_UNTIL, FIRST_RUN_FACTOR = 7, 2      # E0 to E7 take twice the card time on the first run
PASS, NOTE, STOP, INFO = "pass", "note", "stop", "info"
WORD = {PASS: "PASS", NOTE: "CARRY ON (noted)", STOP: "STOP", INFO: "recorded"}
OHM = "Ω"


def _ge(v, lim):
    """v >= lim, with the last binary digit forgiven: 7.38 + 0.02 is not exactly 7.40 in a computer."""
    return v >= lim - 1e-9 * max(1.0, abs(lim))


def _le(v, lim):
    return v <= lim + 1e-9 * max(1.0, abs(lim))


class Reading:
    """One value to write down.
    kind     'num' (typed number), 'yn' (yes / no), 'text' (free note), 'auto' (filled in by the program)
    lo, hi   pass window: numbers, None, or functions of the values entered so far
    want     the required answer ('y' / 'n' for yes-no readings, or an exact value for program readings)
    stop_lo, stop_hi   outside these the supply goes off at once
    soft     True: a miss is noted and the experiment carries on
    soft_lo, soft_hi   a wider window that still lets the experiment carry on, with a note
    when     function of the values: ask only if it returns True (when_text says so on the card)
    window_text   the window in words; required when lo or hi is a function
    soft_text     the wider window in words; required when soft_lo or soft_hi is a function
    """

    def __init__(self, key, label, kind="num", unit="", lo=None, hi=None, stop_lo=None, stop_hi=None, soft=False,
                 soft_lo=None, soft_hi=None, want=None, window_text=None, on_fail=None, on_note=None, when=None, when_text=None,
                 optional=False, expect=None, soft_text=None, plausible=None, check=None, redo=None):
        self.key, self.label, self.kind, self.unit = key, label, kind, unit
        self.lo, self.hi, self.stop_lo, self.stop_hi = lo, hi, stop_lo, stop_hi
        self.soft, self.soft_lo, self.soft_hi, self.want = soft, soft_lo, soft_hi, want
        self.window_text, self.on_fail, self.on_note = window_text, on_fail, on_note
        self.when, self.when_text, self.optional, self.expect, self.soft_text = when, when_text, optional, expect, soft_text
        self.plausible = plausible                     # (lowest, highest) value that can be meant; outside it the program asks again
        self.check = check                             # check(value, values) -> (result, message): replaces the window test (window_text says what passes)
        self.redo = redo                               # text. A typed answer outside its limit then means "do the step again": the run ends unfinished, not with STOP
        if check is not None and not window_text:
            raise ValueError("reading %s: a check function needs window_text for the printed card" % key)
        if (callable(soft_lo) or callable(soft_hi)) and not soft_text:
            raise ValueError("reading %s: a computed wider window needs soft_text for the printed card" % key)
        if (callable(lo) or callable(hi)) and not window_text:
            raise ValueError("reading %s: a computed window needs window_text for the printed card" % key)

    @staticmethod
    def _val(x, values):
        return x(values) if callable(x) else x

    def limits(self, values):
        return self._val(self.lo, values), self._val(self.hi, values)

    def has_window(self):
        return self.want is not None or self.lo is not None or self.hi is not None or self.check is not None

    def off_at_once(self, v, values):
        """True if this number is beyond a limit at which the supply must go off at once."""
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return False
        slo, shi = self._val(self.stop_lo, values), self._val(self.stop_hi, values)
        return (slo is not None and not _ge(v, slo)) or (shi is not None and not _le(v, shi))

    def describe(self, values=None):
        """The window in words, for the card and the report."""
        if self.window_text:
            if values is not None and (callable(self.lo) or callable(self.hi)):
                try:
                    lo, hi = self.limits(values)
                    if lo is None and hi is None:
                        return self.window_text
                    here = ("%s to %s" % (num(lo), num(hi))) if (lo is not None and hi is not None) else (("not above " + num(hi)) if hi is not None else ("not below " + num(lo)))
                    return "%s (here: %s%s)" % (self.window_text, here, (" " + self.unit) if self.unit else "")
                except Exception:
                    pass
            return self.window_text
        if self.want is not None:
            return {"y": "yes", "n": "no"}.get(self.want, str(self.want)) if self.kind == "yn" else str(self.want)
        u = (" " + self.unit) if self.unit else ""
        lo, hi = self.lo, self.hi
        if lo is not None and hi is not None:
            return ("%s%s" % (num(lo), u)) if lo == hi else ("%s to %s%s" % (num(lo), num(hi), u))
        if lo is not None:
            return "not below %s%s" % (num(lo), u)
        if hi is not None:
            return "not above %s%s" % (num(hi), u)
        return self.expect or ""

    def judge(self, v, values):
        """Returns (result, message)."""
        if self.kind == "text" or v is None or v == "":
            return INFO, ""
        if self.check is not None:
            return self.check(v, values)
        if self.want is not None:
            if v == self.want:
                return PASS, ""
            return (NOTE, self.on_note or "not as expected; noted") if self.soft else (STOP, self.on_fail or "")
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return INFO, ""
        lo, hi = self.limits(values)
        slo, shi = self._val(self.stop_lo, values), self._val(self.stop_hi, values)
        if (slo is not None and not _ge(v, slo)) or (shi is not None and not _le(v, shi)):
            return STOP, "SWITCH THE SUPPLY OUTPUT OFF NOW. " + (self.on_fail or "")
        if lo is None and hi is None:
            return INFO, ""
        if (lo is None or _ge(v, lo)) and (hi is None or _le(v, hi)):
            return PASS, ""
        wlo, whi = self._val(self.soft_lo, values), self._val(self.soft_hi, values)
        if wlo is not None or whi is not None:
            if (wlo is None or _ge(v, wlo)) and (whi is None or _le(v, whi)):
                return NOTE, self.on_note or "outside the window, inside the wider one"
            return STOP, self.on_fail or ""
        if self.soft:
            return NOTE, self.on_note or "outside the expected range; noted"
        return STOP, self.on_fail or ""


class Step:
    def __init__(self, text, *readings, auto=None, warn=None):
        self.text, self.readings, self.auto, self.warn = text, list(readings), auto, warn


class Experiment:
    def __init__(self, id, title, goal, why, need, steps, stage, image=None, power="", requires=(), people="", minutes=None,
                 present="", if_stop=None, explain=None, charts=None, constants=None, tables=None, blank=None, if_unfinished=None, fw=None):
        self.id, self.title, self.goal, self.why, self.need, self.steps = id, title, goal, why, need, steps
        self.stage, self.image, self.power, self.requires, self.people, self.minutes = stage, image, power, tuple(requires), people, minutes
        self.present, self.if_stop, self.explain, self.charts, self.constants = present, if_stop, explain, charts, constants
        self.tables, self.blank = tables, blank      # tables(run, store) -> [(title, header row, rows)]; blank: Markdown printed under the card's table
        self.if_unfinished = if_unfinished           # printed when a run ends without a result
        self.fw = fw                                 # firmware (manifest keys) that must be on the board, by the board's record
        keys = [r.key for r in self.readings()]
        if len(keys) != len(set(keys)):
            raise ValueError("%s: a reading key is used twice" % id)

    def readings(self):
        return [r for s in self.steps for r in s.readings]


class Vals(dict):
    """The values of the running experiment, with a way to look at earlier experiments of the same board."""

    def __init__(self, store=None):
        super().__init__()
        self._store = store

    def prev(self, exp_id, key):
        v = self._store.value(exp_id, key) if self._store is not None else None
        if v is None:
            raise KeyError("%s.%s" % (exp_id, key))
        return v


def num(v, sig=5):
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if v == math.inf:
        return "open (OL)"
    if v != v or v == -math.inf:
        return "not a number"
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e15 or a < 1e-3:
        return "%.3g" % v
    if a >= 1e6:
        return "%.0f" % v
    d = max(0, sig - 1 - int(math.floor(math.log10(a))))
    s = "%.*f" % (min(d, 4), v)
    return s.rstrip("0").rstrip(".") if "." in s else s


OTHER_UNITS = ("A", "mA", "uA", "\u00b5A", "V", "mV", "uV", "kV", "W", "mW", "dBm", "dB", "Hz", "kHz", "MHz", "s", "ms")
_GROUPED = re.compile(r"^[+-]?(\d{1,3}),(\d{3})(?![\d.,])")


class Ambiguous(ValueError):
    """A number that can be read in two ways. The text says how to type it."""


def parse_number(text, unit=""):
    """'7.38', '7,38', '7.38 V', 'OL' (open). For resistance fields also '25k', '1.2M', '8300 ohm'.
    The number is taken in the unit of the field. A number typed with another unit, or with letters that are not
    understood, is refused, so that the program asks again instead of guessing. Returns float or raises ValueError."""
    m = _GROUPED.match(text.strip())
    if m and int(m.group(1)) >= 1:                         # '3,001' is 3001 to one reader and 3.001 to another
        raise Ambiguous("%s,%s can mean %s%s or %s.%s. Type it without the comma, with a point for decimals."
                        % (m.group(1), m.group(2), m.group(1), m.group(2), m.group(1), m.group(2)))
    t = text.strip().replace(",", ".")
    if t.lower().replace(" ", "") in ("ol", "o.l", "o.l.", "0.l", "0.l.", "0l", "open", "inf", "over", "overload"):
        if unit not in (OHM, "k" + OHM):                   # an open circuit is a resistance reading; a voltmeter that shows OL is on the wrong range
            raise ValueError(text)
        return math.inf
    body = t
    while body and not (body[-1].isdigit() or body[-1] == "."):
        body = body[:-1]
    tail = t[len(body):].strip().replace(" ", "")
    if not body:
        raise ValueError(text)
    v = float(body)
    if v != v or abs(v) == math.inf:                       # '1e400' is not a reading
        raise ValueError(text)
    if unit in (OHM, "k" + OHM):
        bare = tail.replace("Ω", "").replace("ω", "")
        for word in ("ohms", "ohm", "Ohms", "Ohm", "OHM"):
            bare = bare.replace(word, "")
        if bare in ("", "R", "r"):
            return v
        if bare in ("k", "K"):
            return v * (1e3 if unit == OHM else 1.0)
        if bare in ("M", "Meg", "meg", "MEG"):
            return v * (1e6 if unit == OHM else 1e3)
        raise ValueError(text)                             # '1.2m' can mean milli or mega: ask again
    norm = lambda s: s.lower().replace("°", "").replace(" ", "")          # noqa: E731
    if tail == "" or norm(tail) == norm(unit):
        return v
    raise ValueError(text)


PLAUSIBLE = {"V": (-1.0, 30.0), "A": (0.0, 5.0), "mA": (0.0, 5000.0), "mV": (-3000.0, 3000.0), "°C": (-20.0, 150.0),
             "min": (0.0, 100000.0), "dBm": (-100.0, 40.0), "MHz": (1.0, 1000.0), "k" + OHM: (0.0, 100000.0)}


# ---------------------------------------------------------------- results store
class Store:
    def __init__(self, root, board):
        self.root, self.board = root, str(board)
        self.dir = os.path.join(root, "board_%s" % self.board)
        self.path = os.path.join(self.dir, "results.json")
        self.data = {"board": self.board, "uid": "", "created": now(), "tool": TOOL_VERSION, "runs": []}
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)

    def save(self):
        os.makedirs(self.dir, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1, default=_json_default)
        os.replace(tmp, self.path)

    def add_run(self, run):
        self.data["runs"].append(run)
        self.save()

    def latest(self, exp_id):
        """The newest run that ended with a result (PASS, noted, STOP). A run that was left unfinished
        does not replace the result before it."""
        for r in reversed(self.data["runs"]):
            if r["exp"] == exp_id and r.get("verdict") in (PASS, NOTE, STOP):
                return r
        return None

    def runs_of(self, exp_id):
        return [r for r in self.data["runs"] if r["exp"] == exp_id]

    def value(self, exp_id, key, default=None):
        r = self.latest(exp_id)
        return default if r is None else r["values"].get(key, default)

    def verdict(self, exp_id):
        r = self.latest(exp_id)
        if r is not None:
            return r["verdict"]
        return "incomplete" if self.runs_of(exp_id) else None

    def passed(self, exp_id):
        if self.verdict(exp_id) in (PASS, NOTE):
            return True
        if exp_id == "E0" and self.board not in ("1", "SIM"):       # the PC and the programming head are prepared once, not per board
            if os.path.exists(os.path.join(self.root, "board_1", "results.json")):
                return Store(self.root, "1").verdict("E0") in (PASS, NOTE)
        return False

    def log(self, text):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, "tool_log.txt"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (now(), text))


def _json_default(o):
    return "open" if o == math.inf else str(o)


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def overall(results):
    vs = list(results)
    if STOP in vs:
        return STOP
    if NOTE in vs:
        return NOTE
    return PASS


# ---------------------------------------------------------------- asking at the bench
class Asker:
    """Console questions. `script` (a list of answers) replaces the keyboard in tests and rehearsals."""

    def __init__(self, script=None, out=print):
        self.script, self.out = (list(script) if script is not None else None), out

    def line(self, prompt):
        if self.script is not None:
            if not self.script:
                raise EOFError("the answer list ran out at: " + prompt)
            a = str(self.script.pop(0))
            self.out(prompt + a)
            return a
        return input(prompt)

    def pause(self, prompt="   Press Enter when done (or type q to stop here): "):
        return self.line(prompt).strip().lower() != "q"

    def reading(self, r, values):
        """One answer. None = the operator typed q. '' = skipped (a note, or a number that may be skipped)."""
        unit = (" in %s" % r.unit) if r.unit else ""
        while True:
            if r.kind == "yn":
                a = self.line("   > %s (y/n): " % r.label).strip().lower()
                if a in ("y", "yes"):
                    return "y"
                if a in ("n", "no"):
                    return "n"
                if a == "q":
                    return None
                self.out("     Type y or n.")
            elif r.kind == "text":
                a = self.line("   > %s (Enter to skip): " % r.label).strip()
                return None if a.lower() == "q" else a
            else:
                a = self.line("   > %s%s%s: " % (r.label, unit, " (Enter to skip)" if r.optional else "")).strip()
                if a.lower() == "q":
                    return None
                if a == "" and r.optional:
                    return ""
                try:
                    val = parse_number(a, r.unit)
                except ValueError as e:
                    self.out("     " + (str(e) if isinstance(e, Ambiguous) else "Type a number%s, for example 7.38, with no other unit.%s Type q to stop."
                                        % (unit, " Type OL if the meter shows open." if r.unit in (OHM, "k" + OHM) else "")))
                    continue
                lim = r.plausible if r.plausible is not None else PLAUSIBLE.get(r.unit)
                if lim is not None and val != 0 and val != math.inf and not (lim[0] <= val <= lim[1]):
                    self.out("     %s%s cannot be right for this reading. This field is%s: check the unit and type it again."
                             % (num(val), (" " + r.unit) if r.unit else "", unit or " a plain number"))
                    continue
                if val == math.inf or any(ch.isalpha() for ch in a.replace(r.unit, "")):
                    self.out("     taken as %s%s" % (num(val), (" " + r.unit) if (r.unit and val != math.inf) else ""))
                return val


class ProgramStepError(Exception):
    """A step the program does itself could not be finished (no connection, wrong firmware...)."""


def may_start(exp, store, order=()):
    """None if the experiment may start, or the reason why not."""
    missing = [e for e in exp.requires if not store.passed(e)]
    if missing:
        return "%s cannot start: %s has not passed on board %s yet. Do that first." % (exp.id, ", ".join(missing), store.board)
    ids = list(order)
    for e in (ids[:ids.index(exp.id)] if exp.id in ids else []):
        if store.verdict(e) == STOP:
            return ("%s cannot start: %s ended with STOP on board %s. A stop is cleared only by running %s again after its cause was found."
                    % (exp.id, e, store.board, e))
    return None


def run_experiment(exp, store, asker, ctx, out=print, force=False, order=()):
    """Walks through the steps, judges each reading at once, stops at the first STOP."""
    why = may_start(exp, store, order)
    if why and not force:
        out("\n" + why)
        return None
    reason = ""
    if store.verdict(exp.id) == STOP:
        last = store.latest(exp.id)
        out("\n%s ended with STOP on %s:" % (exp.id, last["started"]))
        for k, m in last.get("messages", {}).items():
            if last["verdicts"].get(k) == STOP:
                out("   %s = %s   %s" % (k, last["values"].get(k), m))
        out("Run it again only if the cause was found and put right, or if the reading was typed wrongly.")
        while True:
            reason = asker.line("   > What was the cause, in a few words (Enter alone = do not run it again): ").strip()
            if reason == "" or reason.lower() == "q":
                out("Nothing was changed.")
                return None
            if len(reason) >= 8 and reason.lower() not in ("yes", "y", "no", "n"):
                break
            out("     Write the cause in a few words, for example: harness wires 2 and 4 were swapped.")
    out("\n" + "=" * 78)
    out("%s  %s      (board %s)" % (exp.id, exp.title, store.board))
    out("=" * 78)
    out("Goal: " + exp.goal)
    if exp.power:
        out("Power: " + exp.power)
    if exp.image:
        out("Firmware on the board: " + exp.image)
    out("Follow the printed card. Type q at any question to leave the experiment unfinished.\n")
    values = Vals(store)
    results, messages = {}, {}
    run = {"exp": exp.id, "started": now(), "values": values, "verdicts": results, "messages": messages, "verdict": None, "tool": TOOL_VERSION}
    if reason:
        run["repeat_reason"] = reason
    stopped, lacking = False, []
    try:
        for i, st in enumerate(exp.steps, 1):
            out("%2d. %s" % (i, st.text))
            if st.warn:
                out("    ! " + st.warn)
            if st.auto is not None:
                try:
                    values.update(st.auto(ctx, values, out) or {})
                except Exception as e:                       # no connection, wrong firmware, program fault: not a board verdict
                    out("    This step was not finished: %s" % e)
                    store.log("%s step %d: %r" % (exp.id, i, e))
                    values["_program_step_%d" % i] = str(e)
                    stopped = True
                    break
            for r in st.readings:
                if r.when is not None and not _safe_when(r, values):
                    continue
                if r.kind == "auto":
                    if r.key not in values:
                        if r.has_window() and not r.optional and st.auto is not None:
                            lacking.append(r.label)
                        continue
                    v = values[r.key]
                else:
                    v = asker.reading(r, values)
                    if v is None:
                        out("    Left unfinished by the operator.")
                        stopped = True
                        break
                    if v == "":
                        continue
                    first = r.judge(v, values)
                    if first[0] == STOP and not r.off_at_once(v, values):       # one mistyped digit must not end a card
                        win = r.describe(values)
                        if r.redo:
                            out("      With this answer the step has to be done again%s" % ((" (expected: %s)." % win) if win else "."))
                        else:
                            out("      This answer is outside its limit and ends the experiment with STOP%s" % ((" (window: %s)." % win) if win else "."))
                        if r.redo or first[1]:
                            out("      " + (r.redo or first[1]))
                        out("      If it was typed wrongly, type the right answer now. If it is right, type it once more.")
                        v2 = asker.reading(r, values)
                        if v2 is None:
                            out("    Left unfinished by the operator.")
                            stopped = True
                            break
                        if v2 != "":
                            v = v2
                    values[r.key] = v
                res, msg = r.judge(v, values)
                if res == STOP and r.redo and r.kind != "auto" and not r.off_at_once(v, values):
                    out("      NOT USED. " + r.redo)                # a slip of the operator, not a fault of the board
                    results[r.key], messages[r.key] = INFO, r.redo
                    values["_redo"] = r.key
                    stopped = True
                    break
                results[r.key], messages[r.key] = res, msg
                if r.kind == "auto":
                    shown = (num(float(v)) + ((" " + r.unit) if r.unit else "")) if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)
                    out("    %-50s %s" % (r.label + ":", shown))
                if res != INFO:
                    win = r.describe(values)
                    out("      %s%s%s" % (WORD[res], ("   window: " + win) if win else "", ("   " + msg) if msg else ""))
                if res == STOP:
                    stopped = True
                    break
            if stopped:
                break
            if not st.readings and st.auto is None:
                if not asker.pause():
                    stopped = True
                    out("    Left unfinished by the operator.")
                    break
    except (KeyboardInterrupt, EOFError):                 # Ctrl+C or a closed window: keep what was typed
        out("\n    Interrupted. What was typed so far is kept as an unfinished run.")
        stopped = True
    run["finished"] = now()
    vs = [v for v in results.values() if v != INFO]
    needed = [r for r in exp.readings() if r.kind in ("num", "yn") and not r.optional and (r.when is None or _safe_when(r, values))]
    complete = all(r.key in values for r in needed) and not lacking
    if STOP in vs:
        run["verdict"] = STOP
    elif stopped or not complete:
        run["verdict"] = "incomplete"
    else:
        run["verdict"] = overall(vs)
    if exp.constants and run["verdict"] in (PASS, NOTE):
        try:
            run["constants"] = exp.constants(values, store)
        except Exception as e:
            store.log("%s constants: %r" % (exp.id, e))
    run["values"] = dict(values)
    if run["verdict"] == "incomplete" and not [r for r in exp.readings() if r.kind != "auto" and r.key in values]:
        out("\nNo reading was typed. This run is not kept in the record.")
        return run
    store.add_run(run)
    out("")
    if run["verdict"] == STOP:
        out("RESULT: STOP.  Supply output off. Do not try the next experiment.")
        for k, m in messages.items():
            if results.get(k) == STOP and m:
                out("  " + m)
        out("  " + (exp.if_stop or "Write down what you saw, take a photo, then run:  py rfvd_lab.py bundle   and send the file."))
    elif run["verdict"] == "incomplete":
        if lacking:
            out("The program did not get: %s." % "; ".join(lacking))
        out("RESULT: not finished. Nothing new is counted as passed. When ready, run it again:  py rfvd_lab.py %s" % exp.id)
        if exp.if_unfinished:
            out("  " + exp.if_unfinished)
    else:
        out("RESULT: %s. Saved to %s" % ("PASS" if run["verdict"] == PASS else "PASS, with notes to report", store.path))
        names = dict((r.key, r.label.split(" (")[0]) for r in exp.readings())
        for k, m in messages.items():
            if results.get(k) == NOTE:
                out("  note (%s): %s" % (names.get(k, k), m or "outside the expected range"))
        if run.get("constants"):
            out("  Values worked out for this board:")
            for k, v in run["constants"].items():
                out("    %s = %s" % (k, num(v) if isinstance(v, float) else v))
    return run


def _safe_when(r, values):
    try:
        return bool(r.when(values))
    except Exception:
        return False


# ---------------------------------------------------------------- the printed card
def pass_cell(r):
    """Text of the Pass column. Never empty: a reading with no window says that it is only recorded."""
    parts = []
    win = r.describe()
    if win:
        parts.append(win)
    lo = None if callable(r.stop_lo) else r.stop_lo
    hi = None if callable(r.stop_hi) else r.stop_hi
    if lo is not None and hi is not None:
        parts.append("**supply off at once outside %s to %s %s**" % (num(lo), num(hi), r.unit))
    elif hi is not None:
        parts.append("**supply off at once above %s %s**" % (num(hi), r.unit))
    elif lo is not None:
        parts.append("**supply off at once below %s %s**" % (num(lo), r.unit))
    if r.soft_text:
        parts.append("carry on with a note: " + r.soft_text)
    elif r.soft_lo is not None or r.soft_hi is not None:
        slo = "" if r.soft_lo is None else num(r.soft_lo)
        shi = "" if r.soft_hi is None else num(r.soft_hi)
        rng = ("%s to %s" % (slo, shi)) if (slo and shi) else (("up to " + shi) if shi else ("from " + slo))
        parts.append("carry on with a note: %s %s" % (rng, r.unit))
    elif r.soft and r.has_window():
        parts.append("if not: note it and carry on")
    if r.redo:
        parts.append("if not: do it again")
    if r.when_text:
        parts.append(r.when_text)
    if r.optional and r.kind == "num":
        parts.append("may be skipped")
    if not parts:
        if r.kind == "text":
            return "note"
        if r.has_window():
            raise ValueError("reading %s has a window but no text for the card" % r.key)
        return "write it down"
    return "; ".join(parts)


def card_markdown(exp):
    import html as _h

    def cell(s):
        return _h.escape(str(s), quote=False)
    n = int(exp.id[1:])
    if exp.minutes and n <= FIRST_RUN_UNTIL:                 # the first experiments: the team is still getting used to the board
        time = "about %d min the first time (the team is getting used to the board); about %d min when it is repeated" % (FIRST_RUN_FACTOR * exp.minutes, exp.minutes)
    else:
        time = "about %s min" % exp.minutes if exp.minutes else ""
    rows = [("Purpose", "%s %s" % (exp.goal, exp.why)), ("Materials needed", "; ".join(exp.need) + "."), ("People needed", exp.people), ("Estimated time", time),
            ("Power", exp.power), ("Firmware", exp.image), ("Passed first", ", ".join(exp.requires)),
            ("Keep at hand", "sheet A (how the cards work, the board pictures)" if n <= 7 else "sheet B (RF rules, RF pictures, set-ups) and sheet A (the board pictures)")]
    o = ["## %s · %s" % (exp.id, exp.title), "", '<table class="facts">']
    for k, v in rows[:4]:
        if v:
            o.append('<tr class="main"><th>%s</th><td>%s</td></tr>' % (k, cell(v)))
    o += ["</table>", "", '<p class="facts2">' + " &nbsp;·&nbsp; ".join("<b>%s:</b> %s" % (k, cell(v)) for k, v in rows[4:] if v) + "</p>", ""]
    if exp.explain:
        o += ["<div class=\"explain\">", "", "**What is going on.** %s" % exp.explain, "", "</div>", ""]
    o += ["| # | Do | Write down | Pass |", "|---|---|---|---|"]
    for i, st in enumerate(exp.steps, 1):
        text = st.text.replace("|", "\\|")
        if st.warn:
            text += " **%s**" % st.warn.replace("|", "\\|")
        if not st.readings:
            o.append("| %d | %s | | |" % (i, text))
            continue
        if all(r.kind == "auto" for r in st.readings):       # what the program reads, the program prints; the card names it in one row
            labels = [r.label.split(" (")[0].replace("|", "/") for r in st.readings]
            names = "; ".join(labels) if len(labels) <= 6 else "; ".join(labels[:5]) + "; and %d more values" % (len(labels) - 5)
            o.append("| %d | %s | Shown and judged by the program: %s | each value is judged on the screen and listed in the report |" % (i, text, names))
            continue
        for j, r in enumerate(st.readings):
            blank = "yes / no" if r.kind == "yn" else ("shown by the program" if r.kind == "auto" else ("______" if r.kind == "text" else "______ " + r.unit))
            o.append("| %s | %s | %s: %s | %s |" % (str(i) if j == 0 else "", text if j == 0 else "", r.label.replace("|", "\\|"), blank, pass_cell(r).replace("|", "\\|")))
    if exp.blank:
        o += ["", exp.blank]
    o += ["", "**If a reading is outside its window:** %s" % (exp.if_stop or "supply output off, write down what you saw, stop, and send the report bundle."), ""]
    seen, hints = {}, []
    for r in exp.readings():
        for kind, text in (("stop", r.on_fail), ("carry on", r.on_note), ("do it again", r.redo)):
            if not text:
                continue
            if (kind, text) in seen:                   # the same hint for many readings is printed once
                seen[(kind, text)][1] += 1
                continue
            seen[(kind, text)] = [r.label.split(" (")[0], 0]
            hints.append((kind, text))
    if hints:
        o += ["**Hints for single readings:**", ""]
        for kind, text in hints:
            label, more = seen[(kind, text)]
            o.append("- *%s%s* (%s): %s" % (label, (" and %d more readings of this card" % more) if more else "", kind, text))
        o.append("")
    if exp.present:
        o += ["**For the presentation:** %s" % exp.present, ""]
    return "\n".join(o)
