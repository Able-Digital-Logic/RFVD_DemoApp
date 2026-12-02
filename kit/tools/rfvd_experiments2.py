"""The experiments of the RFVD SENSOR-D Rev A bring-up, part 2 (E8 to E14): RF input, recording, calibration.

E8, E9    the detector fitted, checked with no power, then read with a meter (bench firmware, no display)
E10       the measurement firmware and its self-test
E11       a first recording read back on the PC: integrity and noise
E12       level steps into the calibration port J701, recorded
E13       calibration through the probe port J702
E14       a first calibrated measurement

Design values are those of the hardware design document (revision 3) and of
Project/06_verification/BRINGUP_REV_A.md; see rfvd_analysis.py. Nothing here has been run on a board.
"""
import csv
import json
import math
import os
import re

import rfvd_analysis as ra
import rfvd_board as rb
import rfvd_read as rr
import rfvd_session as rs
import sim_session as ss
import svgplot as sp
from rfvd_core import NOTE, OHM, PASS, STOP, Ambiguous, Experiment, ProgramStepError, Reading as R, Step as S, now, num, parse_number

ONE_RULE = "supply output off, write down what you saw, stop, and send the report bundle (py rfvd_lab.py bundle)."
RF_RULE = "RF output off first, then the supply output off. Write down what you saw, stop, and send the report bundle (py rfvd_lab.py bundle)."
C64, C128 = ra.CARRIERS["64"], ra.CARRIERS["128"]
DB3_LO, DB3_HI = 10 ** (-3 / 20.0), 10 ** (3 / 20.0)


def mv(c, dbm):
    """Model rise of X in mV for a level in dBm at the J701 adapter."""
    return 1000.0 * ra.model_rise_j701(c, ra.dbm_to_vpk(dbm))


# ------------------------------------------------------------------ E8
def _e8_gate(ctx, values, out):
    """The measurement firmware does not record on a board whose charger chip does not answer: nothing is soldered on such a board yet."""
    if ctx.store.value("E6", "chg_rc") not in (None, 0) or ctx.store.value("E6", "chg_read_rc") not in (None, 0):
        raise ProgramStepError("on this board the charger chip did not answer in E6. The measurement firmware does not record on such a board, "
                               "so the detector is not fitted on it yet. Send the bundle and wait.")
    return {}


def _short(key, where):
    msg = "A reading below 100 " + OHM + " means a short. Do not power the board."
    return R(key, where, unit=OHM, lo=100, on_fail=msg)


E8 = Experiment(
    "E8", "Fit the detector and the RF adapters, then check with no power",
    goal="Have the RF detector U702 and the two cable adapters on the board, and prove with the meter that the RF corner has no short and the designed resistances.",
    why="The detector is the one part the factory did not fit. It is checked without power first, as the whole board was in E1.",
    need=["wrist strap and ESD mat", "magnifier or microscope", "U702 (ADL5511ACPZ), low-temperature solder paste (Sn42/Bi57.6/Ag0.4), flux, bottom preheater, hot-air station",
          "tweezers, isopropyl alcohol to clean the flux", "two U.FL-to-SMA adapter cables (they end in SMA sockets)", "the SMA cable that will go to the generator",
          "one 50 " + OHM + " SMA load (two are better)", "multimeter", "tape or tags to label the adapters", "phone camera", "BOARD_TRAVELER.md (in this kit), step D1"],
    stage=3, image="bringup_bench.hex stays on the board; it is not used here",
    power="none. Supply output off and the harness unplugged from the board.", requires=["E6"],
    people="2 (one solders and measures, one reads the card and types)", minutes=60,
    explain="U702 is a 3 mm square part with its contacts underneath: 16 pads round a centre pad. It is soldered with paste and hot air, not with an iron. "
            "The factory solder on the board melts at 217 °C. The low-temperature paste melts far below that, so with the hot air at 200 °C or less the detector is "
            "soldered and no other part comes loose. Practise once on a bare board of the same order. "
            "The two adapters turn the small sockets J701 and J702 into SMA sockets. A U.FL socket wears with every mating, so each adapter is pushed on once and stays on. "
            "J702 is the port for the probe cable: it has no protection against static, which is why it carries a 50 " + OHM + " load whenever no cable is on it.",
    steps=[
        S("Supply output off. Unplug the harness from J1401. Lift the bar of J801 and unplug both display cables; put the display aside. Take the microSD card out. "
          "Board on the ESD mat, wrist strap on.",
          R("u702_before", "U702 was already on the board before E1", kind="yn"), auto=_e8_gate),
        S("Only if U702 is not fitted yet: solder it as step D1 of BOARD_TRAVELER.md says. Paste on the pads, the part placed with its pin-1 dot at the corner marked "
          "'pin 1' in the RF-corner picture (the north-east corner, towards J701), preheat from below at 90 to 130 °C, hot air at 200 °C or less until the part settles. Clean the flux.",
          R("u702_ok", "Under the magnifier: pin-1 dot at the marked corner, the part flat and square on its pads, no solder bridge", kind="yn", want="y",
            on_fail="Do not power the board. Photograph the part under the magnifier.")),
        S("Leave the R705 land beside J702 empty, unless the team has decided to fit the ESD suppressor (traveler step D2).",
          R("r705", "R705 is fitted", kind="yn")),
        S("Push the two adapters straight down onto J701 and J702 until each clicks. Tape their cables to the bench or to a standoff so that they cannot lever the sockets.",
          R("adapters", "Both adapters clicked on, their cables are held", kind="yn", want="y", on_fail="Do not force an adapter. Send a photo."),
          warn="Never pull an adapter off again, and never pull on its cable."),
        S("Meter on resistance. Do not push a probe into an adapter's socket: screw the SMA cable for the generator onto the J701 adapter and measure at the free end "
          "of that cable, between its centre pin and its metal body.",
          R("r_j701", "J701 through the cable, centre pin to body (the board ends this port in 50 " + OHM + ")", unit=OHM, lo=48, hi=53,
            on_fail="Not 50 " + OHM + ": the adapter is not seated on J701, or the two 100 " + OHM + " resistors R703 and R704 are not as designed. Do not connect a generator.")),
        S("Wrist strap on. Move the cable to the J702 adapter and measure at its free end again: centre pin to body, then centre pin to the north pad of C708 "
          "(RF-corner picture), which reads the two input resistors R706 and R702 in series.",
          R("r_j702", "J702 through the cable, centre pin to body (no path for DC: type OL)", unit=OHM, lo=100000,
            on_fail="A resistance here means a solder bridge at J702, R705 or R706. Do not connect a generator."),
          R("r_series", "J702 centre pin to C708 north pad (3000 " + OHM + ")", unit=OHM, lo=2991, hi=3009, soft_lo=2940, soft_hi=3060,
            on_note="outside the 0.3 % of the calibration procedure, inside 2 %: a handheld meter can be that far off. Repeat with a bench meter before the calibration is used for results",
            on_fail="The input resistors are not as designed, or the adapter is not seated. Do not connect a generator to J702.")),
        S("Take the cable off and screw the 50 " + OHM + " load onto the J702 adapter. Label both adapter cables now: the one that read 50 " + OHM + " is J701 CAL, "
          "the one that read open is J702 PROBE.",
          R("labels", "Both adapters are labelled and the load is on J702", kind="yn", want="y",
            on_fail="Label them before going on: a generator on the wrong port gives a calibration that is wrong and looks right.")),
        S("Black probe on TP505 (ground). Measure to ground; swap the probes for the second TP201 reading.",
          _short("r8_5a", "TP201 (+5V_A, the detector's supply)"), _short("r8_5a_b", "TP201, probes swapped"),
          _short("r8_eref", "TP503 (EREF_RAW)"), _short("r8_venv", "TP501 (VENV_RAW)")),
        S("Photograph the RF corner.",
          R("photo8", "RF corner photographed", kind="yn", want="y", soft=True, on_note="take the photo now")),
    ],
    if_stop="do not power the board. Photograph the RF corner under the magnifier and send the report bundle (py rfvd_lab.py bundle).",
    constants=lambda v, s: {"J701_port_resistance_ohm": v["r_j701"], "J702_series_resistors_ohm": v["r_series"]},
    present="a photo of the fitted detector and the adapters; one line: port resistances as designed (50 " + OHM + ", open, 3000 " + OHM + ").",
)


# ------------------------------------------------------------------ E9
def _e9_charts(run, store):
    v = run["values"]
    if not isinstance(v.get("x0"), (int, float)):
        return []
    series, top = [], 0.0
    for c, key in (("64", "x64"), ("128", "x128")):
        xs, ys = [], []
        for dbm in (0, 10):
            y = v.get("%s_%d" % (key, dbm))
            if isinstance(y, (int, float)):
                xs.append(ra.dbm_to_vpk(dbm))
                ys.append(y - v["x0"])
        if xs:
            series.append(dict(name="board %s, %s (meter)" % (store.board, ra.CARRIERS[c]["name"]), x=xs, y=ys, style="points"))
            top = max(top, max(xs))
    if not series:
        return []
    for c in ("64", "128"):
        series.append(dict(name="model, %s" % ra.CARRIERS[c]["name"], x=[0.2, 1.1], y=[1000.0 * ra.model_rise_j701(c, 0.2), 1000.0 * ra.model_rise_j701(c, 1.1)], style="line"))
    svg = sp.xy(series, title="Detector output against the level at J701 (meter)", xlabel="RF amplitude at the J701 adapter (V peak)",
                ylabel="Rise of VENV - EREF (mV)", note="Meter between TP501 and TP503; the RF-off reading is subtracted. Lines: circuit model, not a measurement.")
    return [("detector_meter", "Detector output read with a meter at two levels and two carriers, against the circuit model", svg)]


def _rise(c, dbm, f):
    return lambda v: v["x0"] + mv(c, dbm) * f


def _e9_check(c, key):
    """+10 dBm: within 3 dB of the model passes, within 6 dB is noted, beyond that the card stops. A reading that is not
    clearly above the 0 dBm reading of the same carrier stops as well: the two were probably read in the wrong order."""
    def check(v, values):
        rise, m, low = v - values["x0"], mv(c, 10), values.get("x%s_0" % c)
        lo, hi = values["x0"] + 0.5 * m, values["x0"] + 2.0 * m
        if key not in values and (abs(v) < 2.0 or (not (lo <= v <= hi) and lo <= 1000.0 * v <= hi)):          # the first look at this answer only
            return STOP, ("This field is in millivolts, and %s looks like a reading in volts: a reading of 82 mV is typed 82, not 0.082. "
                          "If the meter really shows %s mV, type it once more." % (num(v), num(v)))
        if isinstance(low, (int, float)) and rise < 1.5 * (low - values["x0"]):
            return STOP, "The +10 dBm reading must be much larger than the 0 dBm reading of the same carrier. Were the two read in the wrong order?"
        if m * DB3_LO <= rise <= m * DB3_HI:
            first = values.get("x64_10") if c == "128" else None
            if isinstance(first, (int, float)) and first - values["x0"] > 0:           # the two carriers against each other, as the model gives it
                got, want = 20 * math.log10((first - values["x0"]) / rise), 20 * math.log10(mv("64", 10) / mv("128", 10))
                if abs(got - want) > 0.5:
                    return NOTE, ("the 63.87 MHz reading is %+.2f dB against this one, and the circuit model gives %+.2f dB. If the frequency was not changed "
                                  "to 127.73 MHz for this reading, run E9 again: E12 compares its recording with these two readings" % (got, want))
            return PASS, ""
        if m * 0.5 <= rise <= m * 2.0:
            return NOTE, "more than 3 dB from the model; carry on and report it"
        return STOP, ("The detector does not answer to the RF as designed. Check first: RF output on, the right frequency, the cable on the J701 adapter, "
                      "the generator's output set for a 50 ohm load and in dBm. If all are right, stop.")
    return check


def _e9_level(key, c, dbm, hard):
    name = "%s, %s%d dBm" % (ra.CARRIERS[c]["name"], "+" if dbm > 0 else "", dbm)
    m = mv(c, dbm)
    if hard:
        return R(key, name, unit="mV", check=_e9_check(c, key),
                 window_text="RF-off reading plus %.1f to %.1f mV (model %.1f mV); carry on with a note from plus %.1f to plus %.1f mV" % (m * DB3_LO, m * DB3_HI, m, m * 0.5, m * 2.0),
                 on_note="more than 3 dB from the model; carry on and report it",
                 on_fail="The detector does not answer to the RF as designed, or the two readings of a carrier were swapped. Check first: RF output on, the right frequency, "
                         "the cable on the J701 adapter, the generator's output set for a 50 ohm load and in dBm. If all are right, stop.")
    lo_f, hi_f = _rise(c, dbm, 0.5), _rise(c, dbm, 2.0)

    def low(v, values):
        if key not in values and (abs(v) < 2.0 or (not (lo_f(values) <= v <= hi_f(values)) and lo_f(values) <= 1000.0 * v <= hi_f(values))):
            return STOP, ("This field is in millivolts, and %s looks like a reading in volts: a reading of 22 mV is typed 22, not 0.022. "
                          "If the meter really shows %s mV, type it once more." % (num(v), num(v)))
        return (PASS, "") if lo_f(values) <= v <= hi_f(values) else (NOTE, "a low level is read less exactly by the detector and by the meter; noted")

    return R(key, name, unit="mV", check=low,
             window_text="RF-off reading plus %.1f to %.1f mV (model %.1f mV); if not: note it and carry on" % (m * 0.5, m * 2.0, m),
             on_note="a low level is read less exactly by the detector and by the meter; noted")


E9 = Experiment(
    "E9", "Power the detector and read it with the meter",
    goal="See that the detector is alive: its reference voltage, its output with no RF, and its answer to a known RF level on the calibration port.",
    why="This tests the hand-soldered part with a meter alone, before any firmware is asked to digitise its signal.",
    need=["bench supply and harness", "multimeter with a mV range", "RF signal generator for 63.87 and 127.73 MHz that reaches +10 dBm", "SMA cable", "50 " + OHM + " SMA load on J702"],
    stage=3, image="bringup_bench.hex (running; the display is not connected)", power="7.4 V, limit 0.50 A. No USB. Display not connected.",
    requires=["E8"], fw=(None, "bench", "measure", "measure_spe", "measure_nocrc"), people="2", minutes=30,
    explain="The detector turns the RF voltage at its input into two DC voltages: VENV, which rises with the RF level, and EREF, a reference near 1.1 V. "
            "The board measures their difference X = VENV - EREF. With no RF, X is close to zero. Here the meter reads X between two test points, first with no RF and "
            "then with a known level on J701. The display stays unplugged because these test points lie under it. "
            "The expected values come from the circuit model: about 86 mV for each volt of RF amplitude at J701 at 63.87 MHz and 77 mV at 127.73 MHz, "
            "less 7 mV that the detector loses at the bottom of its range. 0 dBm is 0.316 V of amplitude and +10 dBm is 1.00 V. "
            "Set the generator's output for a 50 " + OHM + " load and its level in dBm (into 50 " + OHM + ": 0 dBm is 0.632 V peak-to-peak, +10 dBm is 2.00 V peak-to-peak, "
            "and the limit of +17 dBm is 4.5 V peak-to-peak); "
            "a generator set in volts for a high-impedance load gives half the level.",
    steps=[
        S("Board back on its four standoffs, top side up. Harness plugged into J1401. Display not connected. 50 " + OHM + " load on the J702 adapter, nothing on J701. "
          "Supply 7.4 V, limit 0.50 A, output on. Wait 10 s.",
          R("i9", "Supply current", unit="A", lo=lambda v: v.prev("E4", "i_off") - 0.03, hi=lambda v: v.prev("E4", "i_off") + 0.07, stop_hi=0.35, soft=True,
            window_text="from 0.03 A below to 0.07 A above the screen-off current of E4", on_note="unexpected current with the detector fitted; report it")),
        S("Black probe on TP505 (ground).",
          R("v9_5a", "TP201, +5V_A", unit="V", lo=4.839, hi=5.143, stop_lo=4.75, stop_hi=5.25),
          R("v9_eref", "TP503, EREF_RAW", unit="V", lo=1.0, hi=1.2,
            on_fail="The detector gives no reference voltage: it is not powered, not enabled or not soldered properly.")),
        S("Meter on its mV range. Red probe on TP501, black probe on TP503. No RF. Type the sign the meter shows.",
          R("x0", "TP501 minus TP503 with no RF", unit="mV", lo=-50, hi=50, on_fail="With no RF the two detector outputs must be within 50 mV of each other.")),
        S("Red probe on TP502, black probe on TP501.",
          R("buf", "TP502 minus TP501 (the buffer follows the detector)", unit="mV", lo=-5, hi=5, soft=True, on_note="the buffer stage U501 does not follow the detector output; report it")),
        S("Generator: 63.87 MHz, no modulation, output for a 50 " + OHM + " load, level 0 dBm, RF output OFF. Connect it with the SMA cable to the J701 adapter. Keep the meter leads away from the RF cable. "
          "Red probe on TP501, black probe on TP503 again.",
          warn="Never more than +17 dBm (4.5 V peak-to-peak into 50 " + OHM + ") into J701. Set the level first, then switch RF on."),
        S("RF on, read. Set +10 dBm, read.",
          _e9_level("x64_0", "64", 0, False), _e9_level("x64_10", "64", 10, True)),
        S("RF off. Set 127.73 MHz and 0 dBm. RF on, read. Set +10 dBm, read. RF off.",
          _e9_level("x128_0", "128", 0, False), _e9_level("x128_10", "128", 10, True)),
        S("With RF off, read once more.",
          R("x0_end", "TP501 minus TP503 with no RF, at the end", unit="mV", lo=lambda v: v["x0"] - 3, hi=lambda v: v["x0"] + 3, soft=True,
            window_text="within 3 mV of the first RF-off reading",
            on_note="more than 3 mV from the first reading with RF off. If RF was still on for this reading, switch it off and look at the meter again: when it then reads "
                    "as at the start, this reading was a slip and the first one stands. If the zero really moved, repeat E9 once the board has been on for 15 minutes")),
        S("Supply output off. Take the generator cable off J701."),
    ],
    if_stop=RF_RULE,
    charts=_e9_charts,
    constants=lambda v, s: {"detector_reference_EREF_V": v["v9_eref"], "detector_zero_mV": v["x0"],
                            "meter_response_63.87MHz_dB_from_model": round(20 * math.log10((v["x64_10"] - v["x0"]) / mv("64", 10)), 2),
                            "meter_response_127.73MHz_dB_from_model": round(20 * math.log10((v["x128_10"] - v["x0"]) / mv("128", 10)), 2)},
    present="the chart of detector output against RF amplitude with the model lines (figure E9_detector_meter); one line: reference voltage and zero.",
)


# ====================================================================== shared helpers of E10 to E14
SIM = {"gain": 1.035, "x0": 0.0028, "noise_uv": 55.0, "loss_db": 0.4}      # the simulated board of a rehearsal: invented figures
LSB = 76.294e-6
MEAS = ("measure", "measure_spe", "measure_nocrc")        # manifest keys of the measurement firmware
START_REC = ("Start a recording: wake the screen and go to the main menu (hold MARK for 1.5 s if another screen is shown). The highlight is on RECORD: press RECORD briefly "
             "to open the RECORD screen, then hold RECORD for 1.5 s (do not press MARK on that screen). The screen goes dark and stays dark: the board is recording.")
STOP_REC = "Stop the recording: hold RECORD for 1.5 s. The screen stays dark. Then press RECORD briefly: the screen lights and shows 'Run ended. Data is on the card.'"
NOT_DARK = ("If the screen shows 'Hold RECORD 1.5 s again', do that. If it shows a line that begins with '!', the recording did not start: write the line down. 'NOT STARTED: no SD card': push the card in and wait until the top line "
            "shows SD. 'BATTERY LOW': the board reads less than 6.6 V or cannot read its charger chip. 'START FAILED (n)': write down n and its text.")
NOT_ENDED = ("If the screen stays dark after the short press, the board is still recording: hold RECORD for 2 s, then press it briefly again. "
             "If another text is shown, write it down.")


def r_dark():
    return R("dark", "The screen went dark and stayed dark", kind="yn", want="y", on_fail=NOT_DARK)


def r_ended():
    return R("ended", "The screen shows 'Run ended. Data is on the card.'", kind="yn", want="y", on_fail=NOT_ENDED)
WORDS = {0: "NOT RUN", 1: "PASS", 2: "WARN", 3: "FAIL"}
MEASURE_NAMES = {"measure": "bench_measure.hex", "measure_spe": "bench_measure_spe.hex", "measure_nocrc": "bench_measure_nocrc.hex"}


def ask_number(ctx, prompt, lo, hi, default=None, unit=""):
    while True:
        a = ctx.asker.line(prompt).strip()
        if a.lower() == "q":
            raise ProgramStepError("stopped by the operator")
        if a == "" and default is not None:
            return default
        try:
            v = parse_number(a, unit)
        except Ambiguous as e:
            ctx.out("     %s" % e)
            continue
        except ValueError:
            v = None
        if v is not None and lo <= v <= hi:
            return v
        ctx.out("     Type a number from %s to %s%s." % (num(lo), num(hi), (" " + unit) if unit else ""))


def ask_choice(ctx, prompt, choices):
    while True:
        a = ctx.asker.line(prompt).strip().lower()
        if a == "q":
            raise ProgramStepError("stopped by the operator")
        if a in choices:
            return a
        ctx.out("     Type one of: %s." % ", ".join(choices))


def measure_log(b):
    """Log text of a running measurement firmware; BoardError while it cannot be read."""
    key, text = b.read_log_any()
    if key is None or not key.startswith("measure"):
        raise rb.BoardError("the log of the measurement firmware cannot be read")
    return text


def _sim_x(slope, dbm):
    """The simulated board follows the project's detector model: a straight line with a -5 mV intercept, above a +2 mV no-signal value."""
    return SIM["x0"] + max(0.0, SIM["gain"] * slope * ra.dbm_to_vpk(dbm) + ra.DET_OFFSET - ra.DET_ZERO)


def sim_x701(c, dbm):
    return _sim_x(ra.model_slope_j701(c), dbm)


def sim_x702(c, dbm_at_tee):
    return _sim_x(ra.model_slope_j702(c), dbm_at_tee)


def _closed(sess, what):
    """A recording that can be judged: samples in it, long enough, and ended with a stop."""
    chk = sess.check()
    if chk["samples"] == 0:
        raise ProgramStepError("the recording holds no samples. Record again.")
    if not chk["ended_with_stop"] and chk["block_problems"]:
        raise ProgramStepError("the end of the recording cannot be read: blocks of the file are damaged (%s). Supply off, use another card and run E10 again with it. " % "; ".join(chk["block_problems"][:3]) + what)
    if not chk["ended_with_stop"]:
        raise ProgramStepError("the recording has no stop mark. Either the supply went off before it was stopped (stop with RECORD held 1.5 s, then press RECORD briefly "
                               "and wait for 'Run ended' before the supply goes off), or the board ended it because of an error such as a full card "
                               "(the screen then shows the error). " + what)
    return chk


def _db(r):
    return 20.0 * math.log10(r) if r > 0 else -99.0


# ------------------------------------------------------------------ E10
def _row_check(passes, hard=False, note=None, fail=None, notes=()):
    def check(v, values):
        word = str(v).split(":")[0].strip()
        if word in passes:
            return PASS, ""
        if word in notes:
            return NOTE, note or "a warning: photograph the SELF-TEST screen and report the row"
        return (STOP, fail or "") if hard else (NOTE, note or "not as expected: photograph the SELF-TEST screen and report it")
    return check


def _boot_facts(text):
    fails = [m for _, m in rb.log_lines(text) if m.startswith("init ") and " failed" in m]
    other = [m for m in fails if not m.startswith("init cal_store failed: -11")]
    return {"fw_measure": "loaded and running",
            "boot_ldo": "yes" if "bench display mode" in text else "no",
            "boot_power": "yes" if "PM_BOOT, LDO on, buck off" in text else "no",
            "boot_cal": "none yet (expected)" if len(fails) != len(other) else "one is stored",
            "boot_fail": "; ".join(other) if other else "none"}


def _e10_load(ctx, values, out):
    b = ctx.need_board()

    def look():
        image, snap = b.identify()
        if image is not None:
            return image, snap
        key, text = b.read_log_any()
        if key is not None and key.startswith("measure"):
            return "measure", text
        raise rb.BoardError("no firmware of this kit answers")

    image, info = ctx.retry(look, "check the firmware on the board")
    if image == "storage":
        raise RuntimeError("the storage test firmware is on the board. Run  py rfvd_lab.py flash bench  and then E10 again.")
    if image == "bench":
        p = info["g_bringup_3b"]
        if p["mode"] not in (0, 1):
            raise RuntimeError("the board reports the switching regulator on. Nothing is flashed in that state: supply output off and on, then E10 again.")
        if p["charger_read_rc"] == 0 and p["vbus_mv"] > 1000:
            raise RuntimeError("a USB cable is plugged in. Unplug it and run E10 again.")
    else:
        out("    A measurement firmware is already on the board. The kit's file is loaded again.")
    out("    Loading the measurement firmware (about 30 s). Hold the head steady ...")
    ctx.retry(lambda: ctx.flash("measure"), "load the measurement firmware")
    ctx.sleep(5)
    text = ""
    for _ in range(8):                                   # the start-up can take several seconds (a 32 kHz crystal that does not start adds 5 s)
        text = ctx.retry(lambda: measure_log(b), "read the log of the measurement firmware")
        if "bench display mode" in text:
            break
        ctx.sleep(2)
    return _boot_facts(text)


def _rows(ctx, out, why, at_last="no self-test result arrived in the board's log"):
    """The rows of the newest self-test in the firmware's log; asks the operator to run it if there is none."""
    b = ctx.need_board()
    for n in range(4):
        rows = rb.parse_selftest(ctx.retry(lambda: measure_log(b), "read the self-test result"))
        if "AD7380" in rows and why(rows) is None:
            return rows
        if n == 2:
            out("    If the start picture appeared again while the self-test ran, the board restarted during the test: write that down and report it.")
        out("    " + (why(rows) if "AD7380" in rows else "The board's log holds no self-test result yet.")
            + " On the board: open SELF, press MARK once, then RECORD. Wait until every row shows a result.")
        if not ctx.asker.pause("    Then hold the head on J901 and press Enter (q to stop): "):
            raise ProgramStepError("stopped by the operator")
    raise ProgramStepError(at_last)


def _row_values(rows, suffix=""):
    return {"st%s_%s" % (suffix, n.split()[0].lower()): "%s: %s" % (WORDS.get(r, str(r)), d) for n, (r, d) in rows.items()}


def _e10_selftest(ctx, values, out):
    b = ctx.need_board()
    rows = _rows(ctx, out, lambda r: None)
    res, detail = rows["AD7380"]
    image = ctx.store.data.get("image", "measure")
    if res == 3 and image == "measure":
        nxt = "measure_spe" if "re-arm" in detail else ("measure_nocrc" if ("hw crc" in detail or "rx extra" in detail) else None)
        if nxt is not None:
            out("    AD7380 row: FAIL: %s" % detail)
            out("    The firmware documents this result and a second build for it: %s. It is loaded now (about 30 s). Hold the head steady ..." % MEASURE_NAMES[nxt])
            ctx.retry(lambda: ctx.flash(nxt), "load " + MEASURE_NAMES[nxt])
            ctx.sleep(5)
            ctx.retry(lambda: measure_log(b), "read the log of the measurement firmware")
            if ctx.sim:
                b.link.sim_event("selftest")
            rows = _rows(ctx, out, lambda r: None)
    o = _row_values(rows)
    o["variant"] = MEASURE_NAMES.get(ctx.store.data.get("image", "measure"), "?")
    m = re.search(r"A (-?\d+) B (-?\d+) X (-?\d+)\s*mV", rows["AD7380"][1])
    if m:
        o["adc_eref"] = -int(m.group(1)) / 1000.0          # the row prints A, B and X in millivolts (src/signal/ad7380.c)
        o["adc_x"] = float(m.group(3))
    return o


def _e10_card(ctx, values, out):
    def why(rows):
        return "The newest self-test in the log was run without a card." if rows.get("SD", (0, ""))[1].startswith("no card") else None
    rows = _rows(ctx, out, why, "the self-test still runs without a card: the board does not see the card. Supply output off, push the card in until it clicks "
                                 "(or use another card), supply on, and run E10 again.")
    o = {"st2_sd": "%s: %s" % (WORDS.get(rows["SD"][0], "?"), rows["SD"][1]), "st2_ad7380": "%s: %s" % (WORDS.get(rows["AD7380"][0], "?"), rows["AD7380"][1])}
    w = re.search(r"W (\d+(?:\.\d+)?)", rows["SD"][1])
    if w:
        o["st2_write"] = float(w.group(1))
    return o


def _e10_wait(ctx, values, out):
    if ctx.sim:
        ctx.need_board().link.sim_event("selftest")
    elif not ctx.asker.pause("    Every row shows a result and the head is on J901? Press Enter (q to stop): "):
        raise ProgramStepError("stopped by the operator")
    return {}


def _e10_wait_card(ctx, values, out):
    if ctx.sim:
        ctx.need_board().link.sim_event("card_in")
        ctx.need_board().link.sim_event("selftest")
    elif not ctx.asker.pause("    Card in, self-test run again, head on J901? Press Enter (q to stop): "):
        raise ProgramStepError("stopped by the operator")
    return {}


E10 = Experiment(
    "E10", "Load the measurement firmware and run its self-test",
    goal="Put the firmware that digitises and records the detector signal on the board, and let it test the ADC, the memory and the card.",
    why="This is the first firmware that uses the ADC. It is tried with nothing on the RF ports, first without and then with the card.",
    need=["display, ST-LINK, pogo head and PC as in E4", "50 " + OHM + " load on the J702 adapter", "the microSD card that passed E7"],
    stage=4, image="the program loads bench_measure.hex (or one of its two documented variants)", power="7.4 V, limit 0.50 A. No USB.",
    requires=["E7", "E9"], people="2 (one holds the pogo head)", minutes=30,
    explain="The measurement firmware is the full firmware built with three safety switches: the 3.3 V rail stays on the linear regulator and the switching regulator is never started, "
            "charging is forbidden, and the screen wakes after every reset. The self-test row POWER therefore shows WARN 'buck skipped'; that is the expected result. "
            "The self-test is run on the board; the program then reads its rows from the firmware's own log through the ST-LINK, without resetting the board. "
            "For two ADC results ('re-arm', and 'hw crc' or 'rx extra') the firmware's documents name a second build; the program loads it by itself and says so.",
    steps=[
        S("Supply output off. Board on its standoffs. Put the display back as in E4: tape or paper under it, both cables seated, bars down. No card in the slot. 50 " + OHM + " load on the J702 adapter. "
          "Supply 7.4 V, limit 0.50 A, output on.",
          R("menu10", "A main menu is on the screen (of the bench firmware; of the measurement firmware if E10 is being repeated)", kind="yn", want="y",
            on_fail="Output off. Reseat the display cables as in E4."),
          warn="Never plug or unplug a display cable with the supply on."),
        S("Clip the ST-LINK ground lead first, then hold the pogo head on J901. The program checks the board and loads the measurement firmware.",
          R("fw_measure", "Measurement firmware", kind="auto", want="loaded and running"),
          R("boot_ldo", "Its log says: bench display mode, switching regulator never started", kind="auto", want="yes",
            on_fail="The firmware on the board is not the bench measurement build of this kit. Supply output off."),
          R("boot_power", "Its log says: linear regulator on, switching regulator off at start-up", kind="auto", want="yes", on_fail="Supply output off."),
          R("boot_cal", "Calibration record on the board", kind="auto"),
          R("boot_fail", "Start-up steps that reported a failure", kind="auto", want="none", soft=True, on_note="a part did not start; the self-test below shows which. Report the line"),
          auto=_e10_load),
        S("Look at the screen and at the supply.",
          R("lit10", "The main menu is back on the screen", kind="yn", want="y", on_fail="Wait 10 s and press RECORD once. If it stays dark, run  py rfvd_lab.py bundle  with the head on J901."),
          R("i10", "Supply current, screen on", unit="A", hi=0.35, soft_hi=0.45, stop_hi=0.45, plausible=(0, 3),
            on_note="above the 0.35 A of the bench firmware, below the stop; report it"),
          R("status10", "STATUS (MARK until the highlight is on STATUS, then RECORD): the last line reads 'Bench display: LDO, buck off'", kind="yn", want="y",
            on_fail="Without that line the firmware on the board is not the bench measurement build. Supply output off.")),
        S("Hold MARK for 1.5 s to go back to the main menu. Press MARK until the highlight is on SELF, press RECORD to open it, press MARK once (the highlight moves to RUN), press RECORD. "
          "Wait until every row shows a result. Then hold the head on J901. The SD row fails now because no card is in; that is expected.",
          auto=_e10_wait),
        S("The program reads the self-test rows from the board.",
          R("st_power", "POWER", kind="auto", check=_row_check(("WARN",), hard=True, fail="POWER must read WARN 'buck skipped' with this firmware. Supply output off."), window_text="WARN, 'buck skipped'"),
          R("st_temps", "TEMPS", kind="auto", check=_row_check(("PASS",)), window_text="PASS"),
          R("st_bq25798", "BQ25798 (charger chip)", kind="auto", check=_row_check(("PASS",), hard=True, notes=("WARN",),
            fail="The charger chip does not answer. This firmware does not record without it. Send the bundle."), window_text="PASS (WARN is noted)"),
          R("st_psram", "PSRAM (buffer memory)", kind="auto", check=_row_check(("PASS",), hard=True,
            fail="The buffer memory fails. Recording needs it. Send the bundle."), window_text="PASS"),
          R("st_sd", "SD (no card in the slot)", kind="auto"),
          R("st_ad7380", "AD7380 (the ADC)", kind="auto", check=_row_check(("PASS",), hard=True, notes=("WARN",), fail="The ADC does not pass its self-test. Send the bundle; the row text says which step failed."), window_text="PASS"),
          R("st_mcu", "MCU ADC", kind="auto", check=_row_check(("PASS", "WARN")), window_text="PASS, or WARN"),
          R("st_st7789", "ST7789 (display)", kind="auto", check=_row_check(("PASS",)), window_text="PASS"),
          R("st_ft5426", "FT5426 touch", kind="auto", check=_row_check(("PASS",)), window_text="PASS"),
          R("variant", "Firmware file now on the board", kind="auto"),
          R("adc_eref", "Detector reference read by the ADC", kind="auto", unit="V", lo=1.0, hi=1.2, optional=True,
            on_fail="The ADC does not see the detector's reference of about 1.1 V."),
          R("adc_x", "VENV - EREF read by the ADC, no RF", kind="auto", unit="mV", lo=-50, hi=50, optional=True, on_fail="With no RF the ADC must read within 50 mV of zero."),
          auto=_e10_selftest),
        S("Supply output off. Push the microSD card in until it clicks. Supply on; wait until the top line of the screen shows SD. Run the self-test again as before. "
          "Then hold the head on J901. If the screen stays dark after this power-up: output off, card out, output on; if it then lights, use another card.",
          auto=_e10_wait_card),
        S("The program reads the rows again.",
          R("st2_sd", "SD, card in", kind="auto", check=_row_check(("PASS", "WARN"), hard=True, fail="The card does not pass in this firmware. Supply off, change the card, and run E10 again."), window_text="PASS, or WARN"),
          R("st2_write", "Card write speed", kind="auto", unit="MB/s", lo=6.8, soft_lo=3.4, optional=True, on_note="this card is slow for recording; use a faster card",
            on_fail="This card is far too slow for recording."),
          R("st2_ad7380", "AD7380 again", kind="auto", check=_row_check(("PASS",), hard=True, notes=("WARN",), fail="The ADC passed without the card and fails with it. Send the bundle."), window_text="PASS"),
          auto=_e10_card),
        S("Photograph the SELF-TEST screen.",
          R("photo10", "SELF-TEST screen photographed", kind="yn", want="y", soft=True, on_note="take the photo now")),
    ],
    if_stop=ONE_RULE + " The measurement firmware may stay on the board: it cannot start the switching regulator or the charger.",
    constants=lambda v, s: {"measurement_firmware_file": v.get("variant", "?"), "EREF_read_by_ADC_V": round(v["adc_eref"], 4) if "adc_eref" in v else "not read"},
    present="a photo of the SELF-TEST screen; one line: which firmware file the board needs, and the detector reference as the ADC reads it against the meter reading of E9.",
)


# ------------------------------------------------------------------ E11
def _e11_sim(path):
    ss.make_fast(path, [(22.0, SIM["x0"])], noise_uv=SIM["noise_uv"], marks=(10.0,), seed=11)


def _e11_read(ctx, values, out):
    sess = ctx.recording("E11", sim=_e11_sim)
    chk = _closed(sess, "Record again.")
    if chk["seconds"] < 5:
        raise ProgramStepError("the recording is only %.1f s long. Record 20 s." % chk["seconds"])
    n = ra.noise_report(sess)
    bk1 = n["buckets"]
    per = max(1, int(round(0.001 * sess.fs / chk["bucket_samples"])))            # buckets per millisecond
    ms = [math.fsum(bk1["mean"][i:i + per]) / per for i in range(0, len(bk1["mean"]) - per + 1, per)]
    o = {"rec_s": chk["seconds"], "rec_bad": len(chk["block_problems"]), "rec_gaps": chk["gaps"], "rec_missing": chk["missing_samples"],
         "rec_flags": ", ".join("%s (%d blocks)" % kv for kv in chk["flag_blocks"].items()) or "none", "rec_marks": chk["marks"],
         "rec_fs": sess.fs, "rec_fw": sess.meta["fw_version"], "rec_uid": sess.meta["board_uid"].replace("-", ""),
         "rec_temp": sess.meta["board_temp_c_at_start"], "rec_eref": n["eref_v"], "rec_x0": n["x0_mv"], "rec_noise": n["noise_uv"],
         "rec_noise_1ms": rs.mean_std(ms)[1] * 1e6}
    if chk["block_problems"]:
        out("    Damaged blocks: " + "; ".join(chk["block_problems"][:5]))
    t, m, lo, hi = rs.decimate(bk1, 600)
    ctx.store.data.setdefault("traces", {})["E11"] = {"t": [round(x, 4) for x in t], "m": [round(x * 1e3, 5) for x in m],
                                                       "lo": [round(x * 1e3, 5) for x in lo], "hi": [round(x * 1e3, 5) for x in hi]}
    ctx.store.save()
    ctx.keep_recording(sess, "E11")
    return o


def _e11_charts(run, store):
    v, figs = run["values"], []
    tr = (store.data.get("traces") or {}).get("E11")
    if tr:
        series = [dict(name="highest sample of each group", x=tr["t"], y=tr["hi"], style="line"), dict(name="mean", x=tr["t"], y=tr["m"], style="line"),
                  dict(name="lowest sample of each group", x=tr["t"], y=tr["lo"], style="line")]
        figs.append(("first_recording", "The first recording of board %s with no RF: mean and extreme samples" % store.board,
                     sp.xy(series, title="First recording, no RF", xlabel="Time from the start of the recording (s)", ylabel="X = VENV - EREF (mV)",
                           note="Read from the microSD card. 740 741 samples per second; each point is a group of samples.")))
    if isinstance(v.get("rec_noise"), (int, float)):
        rows = [dict(label="Noise per sample, no RF", value=v["rec_noise"], lo=ra.NOISE_MODEL_UV[0], hi=81.0, unit="µV", verdict=run["verdicts"].get("rec_noise", "pass"))]
        figs.append(("noise", "Noise of one sample with no RF against the model band (65.3 to 81.0 µV); the project plan asks for a closer look above 199.8 µV",
                     sp.windows(rows, title="Noise of the digitised detector signal", note="Standard deviation of X over four windows of 0.2 s. Green band: circuit model, not a measurement.")))
    return figs


def _e11_constants(v, s):
    o = {"noise_per_sample_uV": round(v["rec_noise"], 1), "noise_of_1ms_means_uV": round(v["rec_noise_1ms"], 2), "zero_X0_mV": round(v["rec_x0"], 3)}
    for c in ("64", "128"):
        o["noise_per_sample_at_probe_port_%s_mV" % ra.CARRIERS[c]["name"].replace(" ", "")] = round(v["rec_noise"] * 1e-3 / ra.model_slope_j702(c), 3)
    return o


E11 = Experiment(
    "E11", "Make a first recording and read it on the PC",
    goal="Record 20 s with no RF, read the file on the PC, and see that no data are lost and that the noise is as the model says.",
    why="Calibration uses recordings. This proves the whole chain from the detector to the file with the simplest signal there is: none.",
    need=["microSD card in the board", "card reader on the PC", "50 " + OHM + " loads on the RF adapters (J702 always)"],
    stage=4, image="the measurement firmware loaded in E10", power="7.4 V, limit 0.50 A. No USB.", requires=["E10"], fw=MEAS, people="2", minutes=20,
    explain="A recording is started on the RECORD screen by holding RECORD for 1.5 s (a short press there only changes the carrier label of the file, which does not matter here). "
            "The screen is dark while the board records: the display is switched off so that it cannot disturb the measurement. RECORD held for 1.5 s again stops the "
            "recording; the screen stays dark until the next short press. A press on MARK shorter than half a second puts a mark into the file; nothing shows it. "
            "The board's clock is not set, so the recordings carry dates of the year 2000; the program tells them apart by itself. "
            "On the RECORD screen do not press MARK: it moves the highlight to SCANNER MODE, which keeps the screen dark even after a reset "
            "(to leave it, hold RECORD and MARK together for 3 s).",
    steps=[
        S("Board running, card in (the top line of the screen shows SD), nothing on J701, load on J702. " + START_REC, r_dark()),
        S("Count to 10, press MARK once, briefly, count to 10 again. " + STOP_REC, r_ended()),
        S("Supply output off. Take the card out and put it into the PC's reader."),
        S("The program reads the recording.",
          R("rec_s", "Length of the recording", kind="auto", unit="s", lo=10, hi=120, soft=True, on_note="not the 20 s of the card; carry on"),
          R("rec_bad", "Damaged blocks in the file", kind="auto", want=0, on_fail="Blocks of the file fail their checksum. Supply off, change the card, run E10 again, then record again."),
          R("rec_gaps", "Places where samples are missing", kind="auto", want=0, soft=True, on_note="the board lost samples while writing: the card is too slow or the firmware has a fault. Report it; try a faster card"),
          R("rec_missing", "Samples missing in all", kind="auto"),
          R("rec_flags", "Fault flags set by the firmware", kind="auto", want="none", soft=True, on_note="the firmware flagged blocks; report the text"),
          R("rec_marks", "Marks found (one MARK press)", kind="auto", want=1, soft=True, on_note="the MARK press is not in the file as expected; report it"),
          R("rec_fs", "Sample rate written in the file", kind="auto", unit="S/s", lo=740740, hi=740741, on_fail="The file states another sample rate than this firmware uses."),
          R("rec_fw", "Firmware version written in the file", kind="auto"),
          R("rec_temp", "Board temperature at the start", kind="auto", unit="°C"),
          R("rec_eref", "Detector reference", kind="auto", unit="V", lo=1.0, hi=1.2, on_fail="The recorded reference is not the detector's 1.1 V."),
          R("rec_x0", "X with no RF (the zero)", kind="auto", unit="mV", lo=-50, hi=50, on_fail="The recorded zero is more than 50 mV off."),
          R("rec_noise", "Noise of one sample", kind="auto", unit="µV", lo=20, hi=199.8, soft_lo=20, soft_hi=1e12, soft_text="above 199.8 µV",
            on_note="more than twice the noise of the model. Look for the reason (a generator still connected, a USB cable, a noisy supply) and report it "
                    "before a calibration is used for results. The card does not stop here",
            on_fail="Below 20 µV the samples barely change: the data may be stuck. Run E10 again; if the result stays, stop."),
          R("rec_noise_1ms", "Noise of 1 ms means", kind="auto", unit="µV"),
          auto=_e11_read),
        S("Card back into the board (supply still off)."),
    ],
    if_stop=ONE_RULE,
    charts=_e11_charts, constants=_e11_constants,
    present="the first recording (figure E11_first_recording) and the noise against the model band (figure E11_noise); one line: no samples lost in 20 s.",
)


# ------------------------------------------------------------------ E12
def vpp(dbm):
    """Volts peak-to-peak into a 50 ohm load for a level in dBm."""
    return 2.0 * ra.dbm_to_vpk(dbm)


def _levels_text(levels):
    return ", ".join(("%+g" % d) for d in levels)


def _levels_table(out, levels):
    """The levels as a generator shows them: in dBm, or in volts when its load setting is 50 ohm."""
    out("    Levels in dBm, in this order:  %s" % _levels_text(levels))
    out("    The same levels for a generator that shows volts (its load setting must be 50 ohm):")
    out("        dBm    V peak-to-peak     mV rms")
    for d in levels:
        out("      %+5g       %6.3f        %7.1f" % (d, vpp(d), 1e3 * ra.dbm_to_vpk(d) / math.sqrt(2.0)))


def _staircase(sess, n_levels, what, ctx=None):
    bk = sess.buckets()
    pl = rs.plateaus(bk, min_seconds=1.5, tol_abs=0.0004)

    def confirm(which, seen):                                # only the operator knows whether RF was off: the data cannot tell
        ctx.out("    Before the %s run of levels the reading near the RF-off value is not where the recording started. Against the start: %s." % (which, seen))
        ctx.out("    Either the reading with RF off has moved, or RF was not off all that time (a first level set too low and then put right, or the level only turned down).")
        ctx.out("    y: the run is counted from that stretch. n: it is counted from the start of the recording.")
        return ask_choice(ctx, "   > Was RF OFF during the whole pause before the %s run (y/n): " % which, ("y", "n")) == "y"
    try:
        x0, series = ra.split_series(pl, n_levels, confirm=confirm if ctx is not None else None)
    except ra.StepError as e:
        raise ProgramStepError("the level steps in the recording are not as the card asks: %s. %s" % (e, what))
    if len(series) != 2:
        raise ProgramStepError("the recording holds %d runs of levels; the card asks for two (63.87 MHz, then 127.73 MHz) with RF off in between. "
                               "Steady stretches found, as the rise above the first one: %s. %s" % (len(series), ra.stretches_text(pl, x0), what))
    return bk, x0, series


ZS_NOTE = ("the stretch near the RF-off value before this run lay more than 1 mV from the start of the recording: the board was still settling, or RF was not "
           "off during the pause. The answer given at the question decided from where the run is counted. A zero that moves while a run is made is not taken out. "
           "Let the board warm up and repeat before the numbers are used")


def _zero_note(out, series):
    """Says from where each run of levels is counted. Returns, per run, (the stretch before the run against the start, what was taken off), in mV."""
    res = []
    for c, ser in zip(("64", "128"), series):
        seen, shift, asked = ser[0].get("zero_seen", 0.0) * 1e3, ser[0].get("zero_shift", 0.0) * 1e3, ser[0].get("zero_asked")
        nm = ra.CARRIERS[c]["name"]
        if asked:
            out("    Run at %s: counted from the RF-off stretch just before it (%+.2f mV against the start of the recording), as answered." % (nm, seen))
        elif asked is False:
            out("    Run at %s: counted from the start of the recording, as answered. The stretch before the run lies %+.2f mV from the start." % (nm, seen))
        else:
            out("    Run at %s: counted from the start of the recording. The RF-off stretch before the run lies %+.2f mV from it." % (nm, seen))
        res.append((round(seen, 3), round(shift, 3)))
    return res


def _zs_rows(prefix):
    """The RF-off stretch before each run against the start of the recording: rows of the result, a note above 1 mV, never a stop."""
    return [R("%s_zs%s" % (prefix, c), "%s: RF-off stretch before this run, against the start of the recording" % ra.CARRIERS[c]["name"], kind="auto", unit="mV",
              lo=-1.0, hi=1.0, soft=True, on_note=ZS_NOTE) for c in ("64", "128")]


def _like_e12(ctx, levels, series, x0):
    """True when the first run of the recording answers at its three highest levels like the 63.87 MHz run of the recording
    read for E12: the same generator settings and the same rise of X within 3 %. A recording made on port J701 looks like
    this; one made on J702 does not, unless the two ports answer alike on this board. Only the first run and only the high
    levels are compared: a stray J701 staircase is often one whose second run went wrong, and at the lowest level a tenth
    of a dB of level is 2 % of the rise."""
    v12, z, x = ctx.store.value("E12", "v_inc"), ctx.store.value("E12", "e12_x0"), ctx.store.value("E12", "x_64")
    if not isinstance(v12, list) or not isinstance(x, list) or not isinstance(z, (int, float)) or len(v12) != len(levels) or len(x) != len(series[0]) or len(x) < 3:
        return False
    if any(abs(a / ra.dbm_to_vpk(d) - 1.0) > 0.002 for a, d in zip(v12, levels)):
        return False
    for a, p in list(zip(x, series[0]))[-3:]:
        ref, got = a - z * 1e-3, p["mean"] - x0
        if ref <= 0 or abs(got / ref - 1.0) > 0.03:
            return False
    return True


def _quality(chk, prefix):
    return {prefix + "_gaps": chk["gaps"], prefix + "_bad": len(chk["block_problems"]),
            prefix + "_flags": ", ".join("%s (%d blocks)" % kv for kv in chk["flag_blocks"].items()) or "none"}


def _quality_rows(prefix):
    return [R(prefix + "_gaps", "Places where samples are missing", kind="auto", want=0, soft=True, on_note="samples were lost during this recording; report it"),
            R(prefix + "_bad", "Damaged blocks in the file", kind="auto", want=0, soft=True,
              on_note="blocks of the file fail their checksum and were left out; report it and use another card for the next recording"),
            R(prefix + "_flags", "Fault flags set by the firmware", kind="auto", want="none", soft=True,
              on_note="the firmware flagged blocks of this recording; the text says what. 'at the hardware ceiling' means the level was too high. Report it")]


CARRIER_TOL = 0.5          # dB
FW_RULE, COARSE, ROUGH = "the firmware's rule (0.2 dB from 0.3 V up, 1 dB below)", "1 dB only (a coarse calibration)", "3 dB only (a rough calibration)"


def _range_of(errs, vj):
    """Where the fitted line holds, from the errors of the levels against it (dB): (index of the first level of the range,
    how well the line holds there), or (None, None) if fewer than three of the highest levels lie within 3 dB.
    The range always ends at the highest level and starts above the highest level that misses the limit. The limits are
    tried in turn: the firmware's rule, 1 dB, 3 dB. Level errors of a few tenths of a dB (a spectrum analyser, a
    generator's setting) must not leave a correct operator without a calibration."""
    tiers = ((FW_RULE, lambda e, v: abs(e) <= (0.2 if v >= 0.3 else 1.0)), (COARSE, lambda e, v: abs(e) <= 1.0), (ROUGH, lambda e, v: abs(e) <= 3.0))
    for name, ok in tiers:
        first = _range_start([ok(e, v) for e, v in zip(errs, vj)])
        if len(vj) - first >= 3:
            return first, name
    return None, None


def _range_start(good):
    """Index of the first level of the calibrated range: the one above the highest level that misses the rule."""
    for i in range(len(good) - 1, -1, -1):
        if not good[i]:
            return i + 1
    return 0


SLIP_TOL = 0.3             # dB
ALIKE_NOTE = ("the two runs of levels look alike. A second run made at 63.87 MHz gives exactly that; an adapter cable of a certain length does the same, and at the "
              "probe port nothing else in the recording shows the frequency. If there is any doubt about the generator's frequency in the second run, repeat E13")


def _carrier_check(ctx, out, got, want, raw, ref, also=""):
    """E12. Nothing in a recording says at which carrier a run of levels was made; the board answers the two carriers
    differently, and that difference is the only check there is.
    got   response of the first run against the second in dB, with the level check taken out
    want  what the circuit model gives for 63.87 against 127.73 MHz
    raw   the same difference at the generator's settings. A second run made at the frequency of the first gives 0
          here, whatever the level check said
    ref   this recording against the meter readings of E9, both at the generator's settings (near 0 dB if they agree;
          None if E9 has no readings)
    The recording is refused only if it shows what a slip gives - the two runs alike, or as if made in the other
    order - and E9 says that this board does not answer like that. Every other difference from the model is noted.
    Returns the result as text for the record."""
    slip = "alike" if abs(raw) <= SLIP_TOL else ("as if made in the other order" if abs(raw + want) <= SLIP_TOL else None)
    if slip is not None and ref is not None and abs(ref) > CARRIER_TOL:
        out("    At the generator's settings the first run answers %+.2f dB against the second: the two runs are %s." % (raw, slip))
        out("    By the meter readings of E9 this board does not answer the two carriers like that (%+.2f dB)." % ref)
        ctx.store.log("E12 carrier check refused: at the settings %+.3f dB, with the level check taken out %+.3f dB, model %+.3f dB, against E9 %+.3f dB" % (raw, got, want, ref))
        raise ProgramStepError("the two runs of levels are %s (first against second %+.2f dB at the generator's settings; circuit model %+.2f dB; against the meter "
                               "readings of E9 %+.2f dB). The usual cause: the generator's frequency was not changed for the second run, or the runs were made in the "
                               "other order%s. This recording is not used and nothing is stored. Run E12 again and record the level steps anew. If the frequencies were "
                               "right in both runs and the same happens again, the meter readings of E9 are what does not fit: run E9 again (the two carriers with the "
                               "meter), then E12." % (slip, raw, want, ref, also))
    if abs(got - want) <= CARRIER_TOL:
        return "as the circuit model"
    out("    The response of the first run is %+.2f dB against the second; the circuit model gives %+.2f dB for 63.87 against 127.73 MHz." % (got, want))
    if ref is not None and abs(ref) <= CARRIER_TOL:
        out("    Compared with the meter readings of E9 the two runs fit (%+.2f dB), so the difference is taken as a property of this board." % ref)
        return "not as the circuit model, but as the meter readings of E9"
    out("    The meter readings of E9 do not show this difference either (%s). It is noted, and the recording is used."
        % (("%+.2f dB" % ref) if ref is not None else "there are none to compare with"))
    return "neither as the circuit model nor as the meter readings of E9"


def _ref_e9(ctx, x0, lines, offs):
    """This recording against the meter readings of E9 at the setting +10 dBm, 63.87 MHz minus 127.73 MHz, in dB.
    E9 was read at the generator's setting, so the fitted lines are read at the level that setting really gave
    (offs: level at the cable end against the setting, in dB, from the level check; 0 without one).
    lines: {carrier: (slope, intercept)}. None if E9 has no usable readings."""
    d = {}
    m0 = ctx.store.value("E9", "x0")
    for c in ("64", "128"):
        m10 = ctx.store.value("E9", "x%s_10" % c)
        rise = (lines[c][0] * ra.dbm_to_vpk(10.0 + offs[c]) + lines[c][1] - x0) * 1e3
        if not isinstance(m10, (int, float)) or not isinstance(m0, (int, float)) or m10 - m0 <= 0 or rise <= 0:
            return None
        d[c] = _db(rise / (m10 - m0))
    return d["64"] - d["128"]


def _e12_carrier_rows():
    want = _db(ra.model_slope_j701("64") / ra.model_slope_j701("128"))
    return [R("a_ratio", "Response at 63.87 MHz against 127.73 MHz (model %+.2f dB)" % want, kind="auto", unit="dB", lo=want - CARRIER_TOL, hi=want + CARRIER_TOL, soft=True,
              on_note="the two carriers do not differ as the circuit model says; the next two rows say what the meter readings of E9 show. Report it"),
            R("a_ref", "The same comparison against the meter readings of E9 (0 dB: this recording agrees with them)", kind="auto", unit="dB", optional=True,
              lo=-CARRIER_TOL, hi=CARRIER_TOL, soft=True,
              on_note="this recording and the meter readings of E9 do not show the same difference between the carriers. If this recording fits the circuit model, "
                      "the 127.73 MHz readings of E9 are the doubtful ones; E9 is not used further. Report it"),
            R("a_carriers", "The two carriers differ", kind="auto")]


def r_gen_first(exp_id):
    return R("gen_first", "Frequency the generator shows now, at the end of the first run", unit="MHz", lo=63.4, hi=64.4, plausible=(1.0, 1000.0),
             redo="The first run must be at 63.87 MHz. This recording is not used: stop it (hold RECORD for 1.5 s), then run %s again and record anew. "
                  "The recording just made stays on the card; at the next reading the program lists it as new beside the next one." % exp_id)


def r_gen_now(exp_id):
    return R("gen_now", "Frequency the generator shows now, at the end of the second run", unit="MHz", lo=127.0, hi=128.5, plausible=(1.0, 1000.0),
             redo="The first run must be at 63.87 MHz and the second at 127.73 MHz. This recording is not used: run %s again and record anew. The recording just made "
                  "stays on the card; at the next reading the program lists it as new beside the next one." % exp_id)


def _fit_readings(prefix, c, f, model_slope):
    return {"%s_slope%s" % (prefix, c): f["slope"], "%s_int%s" % (prefix, c): f["intercept"] * 1e3, "%s_db%s" % (prefix, c): _db(f["slope"] / model_slope),
            "%s_hi%s" % (prefix, c): round(f["held_hi_db"], 4), "%s_lo%s" % (prefix, c): round(f["held_lo_db"], 4)}


def _e12_plan(ctx, values, out):
    top = ask_number(ctx, "   > Highest level your generator can give, in dBm (the program uses not more than +17): ", 8, 30, unit="dBm")
    levels = ra.level_list(top)
    _levels_table(out, levels)
    out("    Write them into the table on the card. Each level is held for at least 3 s (count to 5).")
    o = {"gen_max": top, "levels": levels, "n_levels": len(levels), "lvl_from": "generator setting only", "lvl_off64": 0.0, "lvl_off128": 0.0}
    if ask_choice(ctx, "   > Is a 50 ohm power meter or spectrum analyser at hand to check the level at the end of the J701 cable (y/n): ", ("y", "n")) == "y":
        d = levels[1]                                        # a low level: no meter needs an attenuator for it
        out("    Connect the free end of the generator cable straight to the meter, with no attenuator: the level is %+g dBm (%.2f V peak-to-peak, %.0f mV rms)."
            % (d, vpp(d), 1e3 * ra.dbm_to_vpk(d) / math.sqrt(2.0)))
        for attempt in (1, 2):
            for c in ("64", "128"):
                hint = (" (rehearsal: type %.1f)" % (d - SIM["loss_db"])) if ctx.sim else ""
                r = ask_number(ctx, "   > Set %s and %+g dBm, RF on: meter reading in dBm%s: " % (ra.CARRIERS[c]["name"], d, hint), -80, 40, unit="dBm")
                o["lvl_off%s" % c] = r - d
                if abs(o["lvl_off%s" % c]) > 3.0:
                    raise ProgramStepError("the meter reading differs from the generator's setting by more than 3 dB. Check the generator's output setting (50 ohm load, dBm), "
                                           "the frequency set on the meter and the cabling, then start E12 again.")
            if abs(o["lvl_off64"] - o["lvl_off128"]) <= 0.5 or attempt == 2:
                break
            out("     The two readings differ by %.1f dB. A cable loses nearly the same at both carriers: read both once more."
                % abs(o["lvl_off64"] - o["lvl_off128"]))
        o["lvl_from"] = "meter check at the cable end at %+g dBm" % d
        out("    RF off. The level at the cable end is %+.2f dB (63.87 MHz) and %+.2f dB (127.73 MHz) from the setting; every level is corrected by that."
            % (o["lvl_off64"], o["lvl_off128"]))
        out("    Write both readings on the card. Now set 63.87 MHz again and connect the cable to the J701 adapter.")
    else:
        out("    Connect the generator cable to the J701 adapter now.")
    return o


def _e12_sim(levels, ctx):
    same = "same_carrier" in ctx.faults()

    def make(path):
        prof = [(4.0, SIM["x0"])] + [(3.0, sim_x701("64", d - SIM["loss_db"])) for d in levels] + [(5.0, SIM["x0"])] \
            + [(3.0, sim_x701("64" if same else "128", d - SIM["loss_db"])) for d in levels] + [(3.0, SIM["x0"])]
        ss.make_fast(path, prof, noise_uv=SIM["noise_uv"], seed=12)
    return make


def _e12_read(ctx, values, out):
    levels = values["levels"]
    sess = ctx.recording("E12", sim=_e12_sim(levels, ctx))
    chk = _closed(sess, "Record the level steps again.")
    bk, x0, series = _staircase(sess, len(levels), "Record the level steps again.", ctx)
    o = dict(_quality(chk, "e12"), e12_x0=x0 * 1e3, v_inc=[ra.dbm_to_vpk(d) for d in levels])
    o["e12_zs64"], o["e12_zs128"] = [z[0] for z in _zero_note(out, series)]
    slopes, lines = {}, {}
    m0 = ctx.store.value("E9", "x0")
    for c, ser in zip(("64", "128"), series):
        outs = [p["mean"] for p in ser]
        vinc = [ra.dbm_to_vpk(d + values.get("lvl_off%s" % c, 0.0)) for d in levels]
        f = ra.fit_line(vinc, outs)
        slopes[c], lines[c] = f["slope"], (f["slope"], f["intercept"])
        o["v_inc_%s" % c], o["x_%s" % c] = vinc, outs
        o.update(_fit_readings("a", c, f, ra.model_slope_j701(c)))
        m10 = ctx.store.value("E9", "x%s_10" % c)
        if isinstance(m10, (int, float)) and isinstance(m0, (int, float)) and m10 - m0 > 0 and vinc[0] <= ra.dbm_to_vpk(10.0 + values.get("lvl_off%s" % c, 0.0)) <= vinc[-1]:      # +10 dBm is 1.00 V: the fitted line is read there
            o["a_meter%s" % c] = _db((f["slope"] * ra.dbm_to_vpk(10.0 + values.get("lvl_off%s" % c, 0.0)) + f["intercept"] - x0) * 1e3 / (m10 - m0))
    got, want = _db(slopes["64"] / slopes["128"]), _db(ra.model_slope_j701("64") / ra.model_slope_j701("128"))
    offs = {"64": values.get("lvl_off64", 0.0), "128": values.get("lvl_off128", 0.0)}
    raw = got + offs["64"] - offs["128"]                     # the same difference at the generator's settings, before the level check is taken out
    ref = _ref_e9(ctx, x0, lines, offs)
    o["a_ratio"] = got
    if ref is not None:
        o["a_ref"] = round(ref, 3)
    ctx.keep_recording(sess, "E12")                          # before the check, so that a refused recording is on the PC as well
    o["a_carriers"] = _carrier_check(ctx, out, got, want, raw, ref,
                                     also="; a wrong reading in the level check of step 2 looks the same" if values.get("lvl_from", "").startswith("meter") else "")
    return o


def _curve_chart(v, store, prefix, key, model_slope, title, xlabel, name):
    if not any(isinstance(v.get(k), list) for k in (key, key + "_64", key + "_128")):
        return []
    series = []
    x0 = v.get("e12_x0", v.get("e13_x0", 0.0)) if prefix == "a" else v.get("e13_x0", 0.0)
    xs_all = []
    for c in ("64", "128"):
        ys = v.get("x_%s" % c)
        if not isinstance(ys, list):
            continue
        xs = v.get("%s_%s" % (key, c)) or v.get(key)
        if not isinstance(xs, list):
            continue
        xs_all += list(xs)
        series.append(dict(name="board %s, %s" % (store.board, ra.CARRIERS[c]["name"]), x=xs, y=[max(0.05, y * 1e3 - x0) for y in ys], style="points"))
    if not xs_all:
        return []
    lo, hi = min(xs_all), max(xs_all)
    grid = [lo * (hi / lo) ** (i / 24.0) for i in range(25)]
    for c in ("64", "128"):
        s, i = v.get("%s_slope%s" % (prefix, c)), v.get("%s_int%s" % (prefix, c))
        if isinstance(s, (int, float)) and isinstance(i, (int, float)):
            series.append(dict(name="fitted line, %s" % ra.CARRIERS[c]["name"], x=grid, y=[max(0.05, 1e3 * s * g + i - x0) for g in grid], style="line"))
    for c in ("64", "128"):
        series.append(dict(name="model, %s" % ra.CARRIERS[c]["name"], x=grid,
                           y=[max(0.05, 1e3 * (model_slope(c) * g + ra.DET_OFFSET - ra.DET_ZERO)) for g in grid], style="line"))
    svg = sp.xy(series, title=title, xlabel=xlabel, ylabel="Rise of X above its RF-off value (mV)", logx=True, logy=True,
                note="Points: the mean of each level held on the generator, read from the recording. Fitted line: this board. Model: circuit model, not a measurement.")
    return [(name, title + ", both carriers", svg)]


def _e12_tables(run, store):
    v = run["values"]
    if not isinstance(v.get("levels"), list) or not isinstance(v.get("x_64"), list):
        return []
    nan = [float("nan")] * 99
    rows = [["%+g" % d, round(va, 4), round(a * 1e3, 3), round(vb, 4), round(b * 1e3, 3)]
            for d, va, a, vb, b in zip(v["levels"], v.get("v_inc_64", v["v_inc"]), v["x_64"], v.get("v_inc_128", v["v_inc"]), v.get("x_128", nan))]
    return [("Levels into J701 and the recorded X (level known from: %s)" % v.get("lvl_from", "generator setting only"),
             ["generator setting (dBm)", "63.87 MHz: amplitude at J701 (V peak)", "X (mV)", "127.73 MHz: amplitude at J701 (V peak)", "X (mV)"], rows)]


def _fit_rows(prefix, port):
    out = []
    for c in ("64", "128"):
        nm = ra.CARRIERS[c]["name"]
        out += [
            R("%s_slope%s" % (prefix, c), "%s: slope of X against the amplitude at %s" % (nm, port), kind="auto", unit="V per V"),
            R("%s_db%s" % (prefix, c), "%s: that slope against the model" % nm, kind="auto", unit="dB", lo=-3, hi=3, soft_lo=-12, soft_hi=12,
              on_note="more than 3 dB from the model; carry on and report it",
              on_fail="The response is more than 12 dB from the model. Check the cabling, the port and the generator's output setting (50 ohm load, dBm); then stop."),
            R("%s_hi%s" % (prefix, c), "%s: largest error of a level that was not used for the fit, from 0.3 V up" % nm, kind="auto", unit="dB", hi=0.2, soft=True,
              on_note="above the 0.2 dB of the firmware's own pass rule; report it"),
            R("%s_lo%s" % (prefix, c), "%s: largest error of a level that was not used for the fit, below 0.3 V" % nm, kind="auto", unit="dB", hi=1.0, soft=True,
              on_note="above the 1 dB of the firmware's own pass rule; report it"),
        ]
    return out


LEVEL_TABLE = ("**Level check of step 2, if made:** 63.87 MHz ________ dBm · 127.73 MHz ________ dBm\n\n"
               "**Levels (the program prints them in step 2, in dBm and in volts).** Write each level into the first row and tick it when it has been held.\n\n"
               "| level set (dBm) |%s\n|---|%s\n| 63.87 MHz held |%s\n| 127.73 MHz held |%s\n" % (" ________ |" * 8, "---|" * 8, " [ ] |" * 8, " [ ] |" * 8))

E12 = Experiment(
    "E12", "Record level steps on the calibration port J701",
    goal="Step a known RF level up on J701 at both carriers while the board records, and get the response of the whole chain as the board digitises it.",
    why="J701 is a 50 " + OHM + " port, so a generator alone sets a known level there. The curve is needed for the calibration of E13 and repeats the meter check of E9 with all levels.",
    need=["RF signal generator that reaches +8 dBm or more, SMA cable", "50 " + OHM + " load on J702", "a 50 " + OHM + " power meter or spectrum analyser, if there is one (for one level check)",
          "microSD card in the board, card reader on the PC"],
    stage=4, image="the measurement firmware loaded in E10", power="7.4 V, limit 0.50 A. No USB.", requires=["E11"], fw=MEAS,
    people="2 (one at the generator, one at the board and the PC)", minutes=30,
    explain="One recording holds everything: RF off, then the levels from the lowest to the highest at 63.87 MHz, RF off, the same levels at 127.73 MHz, RF off. "
            "The program finds the steady stretches in the recording by itself, so the exact timing does not matter; each level must only be held for 3 s or longer, "
            "the levels must rise, and RF must be off for 5 s before, between and after the two carriers. Half of the levels are used to fit a straight line; "
            "the other half test the line (the firmware's own rule: 0.2 dB from 0.3 V up, 1 dB below). Nothing in the recording says which frequency the generator was at: "
            "63.87 MHz comes first, 127.73 MHz second. The board answers the two carriers differently by about 1 dB; the program compares that difference with the circuit "
            "model and with the meter readings of E9, and does not use a recording in which the two runs look alike although E9 says they should not. "
            "The generator's output is set for a 50 " + OHM + " load; the program prints every level in dBm and in volts.",
    steps=[
        S("Generator: RF output OFF, 63.87 MHz, no modulation. Its cable is connected in step 2. Load on J702. Supply on (7.4 V, limit 0.50 A), board running with the card in.",
          warn="Never more than +17 dBm (4.5 V peak-to-peak into 50 " + OHM + ") into J701."),
        S("The program asks for the highest level of your generator and prints the levels to use. If a 50 " + OHM + " power meter or spectrum analyser is at hand, it then "
          "asks for one reading at the free end of the generator cable at each carrier (low level, no attenuator), so that cable loss and generator error are taken out. "
          "At the end of this step the cable goes onto the J701 adapter.",
          R("n_levels", "Number of levels", kind="auto", lo=5, on_fail="At least 5 levels are needed."),
          R("lvl_from", "Level at J701 known from", kind="auto"),
          R("lvl_off64", "63.87 MHz: level at the cable end against the setting", kind="auto", unit="dB", lo=-2.0, hi=1.0, soft=True,
            on_note="more than a cable normally loses, or more than the generator delivers: check the cable; carry on"),
          R("lvl_off128", "127.73 MHz: level at the cable end against the setting", kind="auto", unit="dB", lo=-2.0, hi=1.0, soft=True,
            on_note="more than a cable normally loses, or more than the generator delivers: check the cable; carry on"),
          auto=_e12_plan),
        S("Set 63.87 MHz and the first level; RF still off. " + START_REC + " Wait 5 s. RF on. Hold each level 3 s or longer, lowest first. "
          "After the highest: RF off, wait 5 s.", r_dark()),
        S("Set 127.73 MHz and the first level again; then RF on. The same levels, lowest first. After the highest: RF off, wait 5 s. " + STOP_REC, r_ended(), r_gen_now("E12")),
        S("Supply output off. Card into the PC's reader."),
        S("The program finds the levels in the recording and fits a line for each carrier.",
          *(_quality_rows("e12") + [R("e12_x0", "X with RF off", kind="auto", unit="mV", lo=-50, hi=50)] + _zs_rows("e12") + _fit_rows("a", "J701")
            + _e12_carrier_rows()
            + [R("a_meter64", "63.87 MHz, +10 dBm: the recorded line against the meter reading of E9", kind="auto", unit="dB", lo=-1, hi=1, soft=True, optional=True,
                 on_note="meter and recording differ by more than 1 dB; report it"),
               R("a_meter128", "127.73 MHz, +10 dBm: the recorded line against the meter reading of E9", kind="auto", unit="dB", lo=-1, hi=1, soft=True, optional=True,
                 on_note="meter and recording differ by more than 1 dB; report it")]),
          auto=_e12_read),
        S("Card back into the board (supply still off)."),
    ],
    blank=LEVEL_TABLE, if_stop=RF_RULE,
    charts=lambda run, store: _curve_chart(run["values"], store, "a", "v_inc", ra.model_slope_j701, "Recorded response to level steps on J701",
                                           "RF amplitude at the J701 adapter (V peak)", "j701_steps"),
    tables=_e12_tables,
    constants=lambda v, s: {"J701_level_known_from": v.get("lvl_from", ""), "J701_slope_63.87MHz_V_per_V": round(v["a_slope64"], 5), "J701_slope_127.73MHz_V_per_V": round(v["a_slope128"], 5),
                            "J701_intercept_63.87MHz_mV": round(v["a_int64"], 3), "J701_intercept_127.73MHz_mV": round(v["a_int128"], 3),
                            "J701_carriers_differ": v.get("a_carriers", "")},
    present="the response curve at both carriers with the fitted and the model lines (figure E12_j701_steps); the error of the levels that test the line, in dB.",
)


# ------------------------------------------------------------------ E13
METERED = "50 ohm meter on the tee (power meter or spectrum analyser)"


def _e13_plan(ctx, values, out):
    drafts = ctx.store.data.setdefault("drafts", {})
    last = drafts.get("E13_plan")
    if last:                                                 # a repeat: the tee may be on the board already, so nothing is measured again unless asked for
        out("    E13 was started before on this board with: %s; attenuator %s dB (%s); highest level %+g dBm."
            % (last["how"], num(last["pad_db"], 4), last["pad_from"], last["levels"][-1]))
        if ask_choice(ctx, "   > Is the set-up unchanged, and are these values to be used again (y/n): ", ("y", "n")) == "y":
            _levels_table(out, last["levels"])
            out("    If the recording of that run is read again instead of a new one: answer steps 3 to 5 from the card as it was filled in then.")
            return dict(last)
    how = ask_choice(ctx, "   > How is the level at the tee known? p = a 50 ohm power meter or spectrum analyser on the tee, g = generator setting only: ", ("p", "g"))
    pad, pad_from = 0.0, "no attenuator"
    lo_level = ra.level_list(8.0, cap=20.0)[0]
    if how == "p":
        out("    The meter will see up to +20 dBm (100 mW) less the attenuator. Look up the highest input of the meter (on its front or in its manual) before you go on.")
        pad = ask_number(ctx, "   > Attenuator in front of that meter, in dB (0 if none): ", 0, 60, unit="dB")
        pad_from = "as typed" if pad > 0 else "no attenuator"
        if pad > 0 and ask_choice(ctx, "   > Measure the attenuator now with two readings (recommended; only while the tee is NOT on the board) (y/n): ", ("y", "n")) == "y":
            out("    First set the generator to %+g dBm (%.2f V peak-to-peak, %.0f mV rms) and 63.87 MHz; RF stays off until that is set."
                % (lo_level, vpp(lo_level), 1e3 * ra.dbm_to_vpk(lo_level) / math.sqrt(2.0)))
            out("    Then: RF on, read the meter, RF off. Take the attenuator out and connect the meter straight to the tee. RF on, read again, RF off. Put the attenuator back.")
            h1 = (" (rehearsal: type %.1f)" % (lo_level - SIM["loss_db"] - pad)) if ctx.sim else ""
            h2 = (" (rehearsal: type %.1f)" % (lo_level - SIM["loss_db"])) if ctx.sim else ""
            r_with = ask_number(ctx, "   > Reading with the attenuator, in dBm%s: " % h1, -80, 40, unit="dBm")
            r_without = ask_number(ctx, "   > Reading without the attenuator, in dBm%s: " % h2, -80, 40, unit="dBm")
            meas = r_without - r_with
            if abs(meas - pad) > 3.0:
                raise ProgramStepError("the two readings give %.1f dB for the attenuator, and %g dB was typed. Check which attenuator is fitted and start E13 again." % (meas, pad))
            out("    The attenuator measures %.2f dB (typed: %g dB). The program uses the measured value." % (meas, pad))
            pad, pad_from = meas, "measured with the meter"
    dflt = ctx.store.value("E12", "gen_max")
    top = ask_number(ctx, "   > Highest level your generator can give, in dBm%s (the program uses not more than +20): " % ((" (Enter = %g)" % dflt) if dflt is not None else ""),
                     8, 30, default=dflt, unit="dBm")
    levels = ra.level_list(top, cap=20.0)
    _levels_table(out, levels)
    if how == "p":
        out("    The meter reads %.1f dB less than the level at the tee, so it will see up to %+.1f dBm." % (pad, levels[-1] - pad))
        out("    At each level wait until the meter is steady and write its reading on the card.")
    plan = {"how": METERED if how == "p" else "generator setting only", "pad_db": pad, "pad_from": pad_from, "tee_max": top, "levels": levels, "n_levels": len(levels)}
    drafts["E13_plan"] = dict(plan)                          # offered again if this run does not end with a pass
    ctx.store.save()
    return plan


def _e13_sim(levels, ctx):
    f = ctx.faults()
    weak = 0.22 if "cal_weak" in f else 1.0

    def x(c, d):
        return SIM["x0"] + weak * (sim_x702(c, d - SIM["loss_db"]) - SIM["x0"])

    def make(path):
        prof = [(4.0, SIM["x0"])] + [(3.0, x("64", d)) for d in levels] + [(5.0, SIM["x0"])] \
            + [(3.0, x("64" if "same_carrier" in f else "128", d)) for d in levels] + [(3.0, SIM["x0"])]
        ss.make_fast(path, prof, noise_uv=SIM["noise_uv"], seed=13)
    return make


def _ask_reads(ctx, out, c, levels, pad, draft):
    """The meter readings of one carrier, each checked against its setting as it is typed. Every accepted reading is kept
    in `draft` (in the board's record, tied to this recording), and a reading kept from an earlier run with the same
    recording is offered as the Enter default. A reading that stands apart from the others of its run is shown once more."""
    nm = ra.CARRIERS[c]["name"]
    olds = list(draft["reads"].get(c, []))
    reads = draft["reads"][c] = []
    for i, d in enumerate(levels):
        old = olds[i] if i < len(olds) else None
        for _ in range(3):
            hint = (" (rehearsal: type %.1f)" % (d - SIM["loss_db"] - pad)) if ctx.sim else ""
            if old is not None:
                hint += " (Enter = %s, typed in the last run)" % num(old)
            try:
                r = ask_number(ctx, "   > %s, level %+g dBm: meter reading in dBm%s: " % (nm, d, hint), -80, 40, default=old, unit="dBm")
            except ProgramStepError:                         # stopped by the operator: the readings kept from the run before stay kept
                reads.extend(olds[len(reads):])
                ctx.store.save()
                raise
            if -3.0 <= r + pad - d <= 3.0 and (not reads or abs((r - reads[-1]) - (d - levels[i - 1])) <= 2.0):
                break
            old = None
            out("     That does not fit: at the setting %+g dBm with %.1f dB in front of the meter the reading should be near %.1f dBm, and above the reading before it by about the step between the two settings. "
                "Type it as written on the card." % (d, pad, d - pad))
        else:
            if reads:
                reads.pop()                                  # the reading before may be the wrong one: it is asked afresh in the next run
            ctx.store.save()
            raise ProgramStepError("the meter readings do not fit the settings. Readings about 3.5 dB low at every level mean that the tee sits on J701 instead of J702; "
                                   "other differences point at the attenuator value, at the table, or at the reading before this one. Put it right and run E13 again; "
                                   "the same recording can be chosen again, and the readings typed before these two are then offered again.")
        reads.append(r)
    offs = [r + pad - d for r, d in zip(reads, levels)]     # what the path between generator and meter loses: nearly the same at every level
    mid = sorted(offs)[len(offs) // 2]
    for i, d in enumerate(levels):
        if abs(offs[i] - mid) > 0.55:
            out("     At %+g dBm the reading %s dBm stands %+.1f dB apart from the other levels of this run. Look at the card." % (d, num(reads[i]), offs[i] - mid))
            reads[i] = ask_number(ctx, "   > %s, level %+g dBm: Enter keeps %s, or type the value from the card: " % (nm, d, num(reads[i])), -80, 40, default=reads[i], unit="dBm")
    ctx.store.save()
    return list(reads)


def _err_table(out, nm, levels, reads, vj, outs, errs, good):
    out("    %s: every level against the fitted line" % nm)
    out("      setting    level typed    amplitude at J702    X above zero    error against the line")
    for d, r, v, x, e, g in zip(levels, reads, vj, outs, errs, good):
        out("      %+5g dBm   %+7.2f dBm    %8.4f V peak   %9.3f mV   %+7.2f dB%s" % (d, r, v, x * 1e3, e, "" if g else "   <-- outside the rule"))


def _e13_read(ctx, values, out):
    levels, pad, metered = values["levels"], values["pad_db"], values["how"] == METERED
    sess = ctx.recording("E13", sim=_e13_sim(levels, ctx))
    chk = _closed(sess, "Record the calibration steps again.")
    bk, x0, series = _staircase(sess, len(levels), "Record the calibration steps again.", ctx)
    if _like_e12(ctx, levels, series, x0):                  # asked before any reading is typed
        out("    At its highest levels this recording answers like the one read for E12, which was made on port J701.")
        if ask_choice(ctx, "   > Was THIS recording made with the tee on J702 (y/n): ", ("y", "n")) == "n":
            raise ProgramStepError("this recording was made on J701, not on J702. Make the recording again with the tee on J702; or, if the right recording "
                                   "is on the card, run E13 again and choose it.")
    basis = "J701: %s; J702: %s" % (ctx.store.value("E12", "lvl_from") or "generator setting only", values["how"])
    o = dict(_quality(chk, "e13"), e13_x0=x0 * 1e3, cal_temp=sess.meta["board_temp_c_at_start"], k_basis=basis)
    shifts = _zero_note(out, series)
    o["e13_zs64"], o["e13_zs128"] = [z[0] for z in shifts]
    cal = {"board": ctx.store.board, "serial": sess.meta["board_uid"].replace("-", ""), "made": now(), "simulated": bool(ctx.sim),
           "firmware_file": MEASURE_NAMES.get(ctx.store.data.get("image", ""), "?"), "firmware_version": sess.meta["fw_version"],
           "level_known_from": values["how"], "pad_db": pad, "pad_value": values.get("pad_from", ""), "divider_ratio_used": rs.K_NOMINAL, "x0_V": x0,
           "recording": os.path.basename(sess.path), "board_temp_c": sess.meta["board_temp_c_at_start"], "warm_minutes": values.get("warm_min"),
           "path_ratio_levels_known_from": basis, "carriers": {}}
    key = getattr(sess, "rec_key", "")
    drafts = ctx.store.data.setdefault("drafts", {})
    old = drafts.get("E13") or {}
    same = bool(metered and key and old.get("rec") == key and old.get("levels") == list(levels) and abs(old.get("pad", -99.0) - pad) < 0.005)
    draft = drafts["E13"] = {"rec": key, "levels": list(levels), "pad": pad, "reads": dict(old.get("reads", {})) if same else {}}
    if same and any(draft["reads"].values()):
        out("    Readings were typed for this recording in an earlier run. They are offered again: press Enter to keep one, or type the right value.")
    slopes, z701 = {}, ctx.store.value("E12", "e12_x0")
    for c, ser in zip(("64", "128"), series):
        nm = ra.CARRIERS[c]["name"]
        outs = [p["mean"] for p in ser]
        if metered:
            out("    Type the meter readings for %s, in the order of the levels." % nm)
            reads = _ask_reads(ctx, out, c, levels, pad, draft)
            vj = [ra.v_j702_from_power(r, pad) for r in reads]
        else:
            reads = list(levels)
            vj = [ra.dbm_to_vpk(d) for d in levels]
        f = ra.fit_line(vj, outs)
        slopes[c] = f["slope"]
        good = [abs(e) <= (0.2 if v >= 0.3 else 1.0) for e, v in zip(f["err_db"], vj)]
        first, holds = _range_of(f["err_db"], vj)
        if holds != FW_RULE:                                 # the firmware's rule leaves no range: the table is shown, and the line is taken with what it does hold
            _err_table(out, nm, levels, reads, vj, [x - x0 for x in outs], f["err_db"], good)
            out("    One wrong reading bends the fitted line, so that other levels show an error as well: the largest error is not always at the wrong reading.")
            if holds is None:
                raise ProgramStepError("at %s fewer than three of the highest levels lie within 3 dB of the fitted line: these levels and this recording do not belong "
                                       "together. %s" % (nm, "Compare every reading with the card and run E13 again with the same recording; the readings are offered again."
                                                         if metered else "With the generator's setting as the level (method g) that means steps of the generator that are "
                                                         "more than 3 dB wrong, or levels set in another order: repeat E13, with a meter on the tee if there is one."))
            out("    %s: fewer than three of the highest levels meet the firmware's rule (0.2 dB from 0.3 V up, 1 dB below). Within %s the line holds from %s V peak up."
                % (nm, holds.split(" only")[0], num(vj[first], 3)))
            if metered and ask_choice(ctx, "   > Compare the table above with the card. Is every reading typed as it is written on the card (y/n): ", ("y", "n")) == "n":
                raise ProgramStepError("a reading was typed wrongly. Run E13 again with the same recording: the readings are offered again and the wrong one can be corrected.")
        elif first:
            out("    %s: the %d lowest level(s) miss the rule. They lie below the calibrated range, which starts at %s V peak." % (nm, first, num(vj[first], 3)))
        o["v_j702_%s" % c], o["x_%s" % c], o["read_%s" % c], o["err_%s" % c] = vj, outs, reads, f["err_db"]
        o.update(_fit_readings("b", c, f, ra.model_slope_j702(c)))
        o["b_vmin%s" % c], o["b_vmax%s" % c], o["b_below%s" % c], o["b_holds%s" % c] = vj[first], max(vj), first, holds
        entry = {"carrier": nm, "slope_V_per_V": f["slope"], "intercept_V": f["intercept"], "valid_from_V": vj[first], "valid_to_V": max(vj), "line_holds_within": holds,
                 "zero_before_run_mV": shifts[("64", "128").index(c)][0], "zero_taken_off_mV": shifts[("64", "128").index(c)][1],
                 "within_1dB_from_V": vj[_range_start([abs(e) <= 1.0 for e in f["err_db"]])] if holds == FW_RULE else vj[first],
                 "held_out_error_dB_from_0.3V": f["held_hi_db"], "held_out_error_dB_below_0.3V": f["held_lo_db"], "levels_V": vj, "x_V": outs}
        v701 = ctx.store.value("E12", "v_inc_%s" % c) or ctx.store.value("E12", "v_inc")
        x701 = ctx.store.value("E12", "x_%s" % c)
        if isinstance(v701, list) and isinstance(x701, list) and isinstance(z701, (int, float)):
            try:                                             # both recordings less their own zero: a zero that moved between E12 and E13 does not enter K
                k, spread, n = ra.path_ratio(v701, [x - z701 * 1e-3 for x in x701], vj, [x - x0 for x in outs])
                o["k_%s" % c], o["k_spread%s" % c], o["k_n%s" % c] = k, round(spread, 3), n
                entry.update(path_ratio_K=k, path_ratio_spread_dB=spread, path_ratio_levels=n)
            except Exception as e:                           # no J702 level in the range, or no common output range between the two ports
                out("    The path ratio for %s could not be worked out: %s" % (nm, e))
        cal["carriers"][c] = entry
    got = _db(slopes["64"] / slopes["128"])                  # no model figure is used here: the adapter cable between tee and board changes this difference
    got = round(got, 2) + 0.0                                # no "-0.00" in a text
    o["b_ratio"] = got
    o["b_carriers"] = cal["carriers_differ"] = ("look alike (%+.2f dB)" % got) if abs(got) < 0.4 else ("differ by %+.2f dB" % got)
    if abs(got) < 0.4:
        out("    The two runs of levels look alike (%+.2f dB). A second run made at 63.87 MHz looks like this." % got)
    o["cal_draft"] = cal                                     # kept as the board's calibration only if this experiment ends with a pass
    ctx.keep_recording(sess, "E13")
    return o


def _e13_tables(run, store):
    v, tabs = run["values"], []
    for c in ("64", "128"):
        if not isinstance(v.get("v_j702_%s" % c), list):
            continue
        errs = v.get("err_%s" % c) or [float("nan")] * 99
        rows = [["%+g" % d, round(r, 2), round(vj, 4), round(x * 1e3, 3), round(e, 3), "tests the line" if i % 2 else "fits the line"]
                for i, (d, r, vj, x, e) in enumerate(zip(v["levels"], v["read_%s" % c], v["v_j702_%s" % c], v["x_%s" % c], errs))]
        tabs.append(("Calibration points at %s (level known from: %s)" % (ra.CARRIERS[c]["name"], v.get("how", "")),
                     ["setting (dBm)", "reading (dBm)", "amplitude at J702 (V peak)", "X (mV)", "error against the line (dB)", "use"], rows))
    return tabs


def _e13_constants(v, s):
    o = {"level_known_from": v["how"], "attenuator_dB": "%s (%s)" % (num(v["pad_db"], 4), v.get("pad_from", "")), "K_rests_on": v.get("k_basis", ""),
         "carriers_differ": v.get("b_carriers", "")}
    for c in ("64", "128"):
        nm = ra.CARRIERS[c]["name"].replace(" ", "")
        o["J702_slope_%s_V_per_V" % nm] = round(v["b_slope%s" % c], 5)
        o["J702_intercept_%s_mV" % nm] = round(v["b_int%s" % c], 3)
        o["calibrated_range_%s_V_peak" % nm] = "%s to %s" % (num(v["b_vmin%s" % c], 3), num(v["b_vmax%s" % c], 3))
        o["line_holds_within_%s" % nm] = v.get("b_holds%s" % c, "")
        if "k_%s" % c in v:
            o["path_ratio_K_%s" % nm] = round(v["k_%s" % c], 4)
    cal = v.get("cal_draft")
    if cal:                                                  # this function runs only when the experiment has ended with a pass
        s.data["calibration"] = cal
        (s.data.get("drafts") or {}).pop("E13", None)        # the typed readings are in the result now
        (s.data.get("drafts") or {}).pop("E13_plan", None)
        with open(os.path.join(s.dir, "calibration.json"), "w", encoding="utf-8") as fh:
            json.dump(cal, fh, indent=1)
    return o


def _k_rows():
    out = []
    note = ("outside 1.04 to 1.12, the range of the calibration procedure for the port itself. In this kit the level is taken at the tee: the adapter cable between tee "
            "and board raises K, more at 127.73 MHz, and K carries the error of the levels on both ports (last row). A K of 1.00 to 1.03 at both carriers with "
            "almost no spread is what a recording made on J701 gives: then the wrong recording was read. Report it")
    for c in ("64", "128"):
        nm, km = ra.CARRIERS[c]["name"], ra.CARRIERS[c]["k_inc"]
        if c == "64":                                        # the one cross-check of the absolute level; at 127.73 MHz the adapter cable weighs too much for a limit
            k = R("k_64", "%s: path ratio K between the two ports (model at the board %.4f)" % (nm, km), kind="auto", lo=1.04, hi=1.12, soft_lo=0.85, soft_hi=1.45,
                  optional=True, on_note=note,
                  on_fail="K at 63.87 MHz is far from the design value: the attenuator value, a meter reading, the port (is the tee on J702?) or the J701 levels of E12 "
                          "are wrong. With the generator's setting as the level (method g) look for: no 50 " + OHM + " load on the second arm of the tee, a level set wrongly, "
                          "or a wrong reading in the level check of E12. Find which, then repeat E13, and E12 if its levels were not checked with a meter.")
        else:
            k = R("k_128", "%s: path ratio K between the two ports (model at the board %.4f)" % (nm, km), kind="auto", lo=1.04, hi=1.12, soft=True, optional=True, on_note=note)
        out += [k,
                R("k_spread%s" % c, "%s: spread of K over the levels" % nm, kind="auto", unit="dB", hi=0.05, soft=True, optional=True,
                  on_note="K changes with the level by more than 0.05 dB; report it"),
                R("k_n%s" % c, "%s: J702 levels between 0.3 and 2.8 V used for K" % nm, kind="auto", optional=True)]
    return out


def _range_rows():
    weak = ("fewer than three levels meet the firmware's rule: this calibration is a coarse or a rough one, as the row says. The table of points shows the error of "
            "every level. Report it")
    rows = []
    for c in ("64", "128"):
        nm = ra.CARRIERS[c]["name"]
        rows += [R("b_holds%s" % c, "%s: the line holds within" % nm, kind="auto", window_text="the firmware's rule (0.2 dB from 0.3 V up, 1 dB below)",
                   check=lambda v, values: (PASS, "") if v == FW_RULE else (NOTE, weak), on_note=weak),
                 R("b_below%s" % c, "%s: levels below the calibrated range" % nm, kind="auto", want=0, soft=True,
                   on_note="the lowest levels are not on the line within the rule; the calibrated range starts above them. Report it with the table of points")]
    return rows


READ_TABLE = ("**Attenuator (step 2):** typed ________ dB · reading with it ________ dBm · reading without it ________ dBm\n\n"
              "**Readings.** Write the levels into the first row and the meter reading at each level below it (method g: tick the level).\n\n"
              "| level set (dBm) |%s\n|---|%s\n| 63.87 MHz reading (dBm) |%s\n| 127.73 MHz reading (dBm) |%s\n" % ((" ________ |" * 9, "---|" * 9) + (" ________ |" * 9,) * 2))

E13 = Experiment(
    "E13", "Calibrate through the probe port J702",
    goal="Find this board's own straight line from the RF amplitude at the probe port to the recorded value X, at both carriers, and the ratio K between the two ports.",
    why="The probe port is the one the board measures with, and its response differs from board to board. This is the number that turns later recordings into volts.",
    need=["RF signal generator, two SMA cables, an SMA tee that fits straight onto the adapter (the adapters end in SMA sockets)",
          "a 50 " + OHM + " power meter or spectrum analyser with an attenuator in front of it (method p), or one more 50 " + OHM + " load for the tee (method g)",
          "microSD card in the board, card reader on the PC"],
    stage=5, image="the measurement firmware loaded in E10", power="7.4 V, limit 0.50 A. No USB.", requires=["E12"], fw=MEAS,
    people="3 (generator, meter and card, board and PC)", minutes=60,
    explain="J702 is not a 50 " + OHM + " port: it takes almost no power, so a generator alone does not define the voltage there. The tee does: the generator feeds the tee, "
            "one arm goes to a 50 " + OHM + " meter, the third sits directly on the J702 adapter. The voltage at the adapter is then the voltage across the meter, and the "
            "program works it out from the meter reading and the attenuator. Every centimetre of cable between tee and adapter changes the voltage at 127.73 MHz, so the "
            "tee goes straight onto the adapter. Method g (no meter) takes the generator's setting as the level; it is good to about 1 dB and the report says so. "
            "This kit calibrates up to +20 dBm (3.2 V peak, 6.3 V peak-to-peak into 50 " + OHM + "); the port measures up to 18 V peak, which needs an amplifier and is not "
            "part of this kit. Only levels that were set are calibrated: the report states the range. The reading drifts while the board warms up: the project procedure "
            "asks for 65 minutes with the supply on, without a break, before a calibration that is used for results; a calibration made sooner is a first trial. "
            "K is the ratio of the J701 level to the J702 level that give the same reading; with K a later check needs only a generator on J701. K is only as good as the "
            "levels on both ports, and the report says how each was known. The adapter cable between tee and board is part of what is calibrated: it makes the voltage at "
            "the board higher than at the tee, more at 127.73 MHz than at 63.87 MHz (by calculation for the 95 mm cable, with a velocity factor of 0.7 assumed, not "
            "measured: about 0.2 dB and 0.6 to 1 dB). The response and K therefore lie somewhat above the circuit model's, and at the tee the two carriers lie closer "
            "together than at the board; the program does not judge the frequency from them. That is why the generator's frequency is typed after each run. "
            "A calibration belongs to the board as it is: after R705 is fitted or an adapter is changed, E13 is done again. "
            "The time on this card does not include the warm-up.",
    steps=[
        S("Away from the board: generator cable on one arm of the tee, RF output OFF, 63.87 MHz; attenuator and meter on the second arm (method g: a 50 " + OHM + " load "
          "there). The third arm stays free for now, and the load stays on the J702 adapter.",
          warn="This kit never sets more than +20 dBm (6.3 V peak-to-peak into 50 " + OHM + ") at the tee. Check the highest input of the meter."),
        S("The program asks how the level is known and for the attenuator (it measures the attenuator with two readings, now, while the tee is not on the board), "
          "then for the highest level, and prints the levels to use. When E13 is run again, it first offers the values of the run before.",
          R("how", "Level at the tee known from", kind="auto"),
          R("pad_db", "Attenuator in front of the meter", kind="auto", unit="dB"),
          R("pad_from", "Attenuator value", kind="auto", optional=True, window_text="measured with the meter, or no attenuator",
            check=lambda v, values: (PASS, "") if v in ("measured with the meter", "no attenuator") else (NOTE, "the attenuator value was not measured: an error in it goes straight into the calibration"),
            on_note="the attenuator value was not measured: an error in it goes straight into the calibration"),
          R("n_levels", "Number of levels", kind="auto", lo=5, on_fail="At least 5 levels are needed."),
          auto=_e13_plan),
        S("For a new recording (not when E13 is repeated with the recording of the run before): supply still off, card into the PC's reader, and rename the folder REC "
          "inside the folder RFVD on the card, for example to REC_1 (REC_2 the next time). Nothing is deleted; the board makes a new folder REC, and the program "
          "then takes the new recording by itself. Card back into the board. "
          "Wrist strap on. Touch the metal body of the tee to the body of the J701 adapter for a moment. Take the load off the J702 adapter and screw the free arm of the "
          "tee straight onto it. Nothing is connected to J701. Supply on (7.4 V, limit 0.50 A). For a calibration that is used for results, wait now until the supply "
          "has been on for 65 minutes without a break.",
          R("warm_min", "Time since the supply was switched on", unit="min", lo=65, soft=True,
            on_note="less than the 65 minutes of the project procedure: this calibration is a first trial. Repeat E13 with a warm board before its numbers are used for results"),
          warn="Never touch the centre contact of J702."),
        S("Set 63.87 MHz and the first level; RF still off. " + START_REC + " Wait 5 s. RF on. At each level wait until the meter is steady, "
          "write its reading into the table, then go to the next level. After the highest: RF off, wait 5 s.", r_dark(), r_gen_first("E13")),
        S("Set 127.73 MHz and the first level again; then RF on. The same levels, lowest first, a reading at each. After the highest: RF off, wait 5 s. " + STOP_REC,
          r_ended(), r_gen_now("E13")),
        S("Supply output off. Card into the PC's reader. The program reads the recording, asks for the readings of the table and fits this board's line.",
          *(_quality_rows("e13") + [R("e13_x0", "X with RF off", kind="auto", unit="mV", lo=-50, hi=50),
                                    R("cal_temp", "Board temperature at the start of the recording", kind="auto", unit="°C")] + _zs_rows("e13")
            + _fit_rows("b", "J702") + _range_rows()
            + [R("b_ratio", "Response at 63.87 MHz against 127.73 MHz, at the tee", kind="auto", unit="dB"),
               R("b_carriers", "The two runs of levels", kind="auto", window_text="differ by 0.4 dB or more",
                 check=lambda v, values: (NOTE, ALIKE_NOTE) if str(v).startswith("look alike") else (PASS, ""), on_note=ALIKE_NOTE)]
            + _k_rows()
            + [R("k_basis", "K rests on levels known from", kind="auto")]),
          auto=_e13_read),
        S("RF off. If E14 follows now, the tee stays where it is. If not: take the tee off the J702 adapter and put the 50 " + OHM + " load back on it. "
          "Card back into the board (supply still off)."),
    ],
    blank=READ_TABLE, if_stop=RF_RULE,
    charts=lambda run, store: _curve_chart(run["values"], store, "b", "v_j702", ra.model_slope_j702, "Calibration through the probe port J702",
                                           "RF amplitude at the J702 adapter (V peak)", "calibration"),
    tables=_e13_tables, constants=_e13_constants,
    present="the calibration curve of the board at both carriers (figure E13_calibration), the table of points, the error of the levels that test the line, the calibrated "
            "range, and K against the model, with how each level was known.",
)


# ------------------------------------------------------------------ E14 and the volts command
ZERO_SURE, ZERO_ASK = 0.001, 0.010       # V. A start within 1 mV of the calibration's zero is RF off; up to 10 mV the operator is asked


def label_of(sess):
    """The carrier label of a recording, set on the RECORD screen: (text, '64' / '128' / None, True if it is the power-up default)."""
    i = sess.meta.get("carrier", 0)
    text = rr.CARRIERS[i] if 0 <= i < len(rr.CARRIERS) else "number %s" % i
    return text, {0: "64", 1: "64", 2: "128", 3: "128"}.get(i), i == 0


def zero_question(ctx):
    """Asks whether RF was off at the start of a recording whose start is not at the calibration's zero."""
    return lambda mv_off: ask_choice(ctx, "   > The recording starts %+.1f mV away from the zero of the calibration. Was RF off during its first 3 s (y/n): " % mv_off,
                                     ("y", "n")) == "y"


def no_zero_text(drift_mv):
    if drift_mv is None:
        return "the recording does not start with a steady stretch"
    if abs(drift_mv) > ZERO_ASK * 1e3:
        return "the recording starts %+.1f mV away from the zero of the calibration: RF was on at its start" % drift_mv
    return "RF was on during the first 3 s of the recording, as answered"


def volts_of(sess, cal, c, confirm=None):
    """(buckets in volts peak at the J702 adapter, RF-off level used or None, plateaus in X, conversion function, start minus calibration zero in mV or None).
    The recording's own RF-off stretch at its start is the zero, so a drift of the zero since the calibration does not enter.
    A start within 1 mV of the calibration's zero counts as RF off; from 1 to 10 mV `confirm(mV)` is asked, because a zero that
    has drifted and a small RF level look the same; beyond 10 mV the start is not RF off."""
    k = cal["carriers"][c]
    bk = sess.buckets(k=cal.get("divider_ratio_used", rs.K_NOMINAL))
    pl = rs.plateaus(bk, min_seconds=1.0, tol_abs=0.0004)
    x_off, drift = None, None
    if pl and pl[0]["t0"] < 5.0:
        drift = pl[0]["mean"] - cal["x0_V"]
        if abs(drift) <= ZERO_SURE or (abs(drift) <= ZERO_ASK and confirm is not None and confirm(drift * 1e3)):
            x_off = pl[0]["mean"]
    zero = (x_off - cal["x0_V"]) if x_off is not None else 0.0
    conv = lambda x: (x - zero - k["intercept_V"]) / k["slope_V_per_V"]             # noqa: E731
    vb = {"t": bk["t"], "mean": [conv(x) for x in bk["mean"]], "lo": [conv(x) for x in bk["lo"]], "hi": [conv(x) for x in bk["hi"]]}
    return vb, x_off, pl, conv, (None if drift is None else drift * 1e3)


def _e14_sim(c, dbm, ctx=None):
    f = ctx.faults() if ctx is not None else ()
    if "e14_carrier" in f:                                   # the generator was at the other carrier than the one typed
        c = "128" if c == "64" else "64"
    d = 0.0035 if "e14_zero" in f else 0.0003                # the zero has moved since the calibration

    def make(path):
        ss.make_fast(path, [(4.0, SIM["x0"] + d), (8.0, sim_x702(c, dbm - SIM["loss_db"]) + d), (3.0, SIM["x0"] + d)], noise_uv=SIM["noise_uv"], seed=14)
    return make


def _e14_read(ctx, values, out):
    cal = ctx.store.data.get("calibration")
    if not cal or ctx.store.verdict("E13") not in (PASS, NOTE):
        raise ProgramStepError("this board has no calibration that passed. Do E13 first.")
    c = "64" if values["chk_mhz"] < 96 else "128"
    metered = cal["level_known_from"] == METERED
    applied_dbm = values["chk_read"] + (cal["pad_db"] if metered else 0.0)
    fixed = {}
    if applied_dbm > 20.5:                                   # more than the kit sets: most likely the generator's setting typed in place of the meter's reading
        out("    The reading typed gives %+.1f dBm at the tee, more than this kit sets. With a meter on the tee it is the meter's reading that is typed; "
            "the program adds the attenuator." % applied_dbm)
        fixed["chk_read"] = ask_number(ctx, "   > Meter reading at that level, in dBm (Enter keeps %s): " % num(values["chk_read"]), -80, 40, default=values["chk_read"], unit="dBm")
        applied_dbm = fixed["chk_read"] + (cal["pad_db"] if metered else 0.0)
    v_applied = ra.dbm_to_vpk(applied_dbm)
    sess = ctx.recording("E14", sim=_e14_sim(c, applied_dbm + (SIM["loss_db"] if metered else 0.0), ctx))
    chk = _closed(sess, "Record again.")
    vb, x_off, pl, conv, drift = volts_of(sess, cal, c, confirm=zero_question(ctx))
    if x_off is None:
        raise ProgramStepError(no_zero_text(drift) + ". Every recording that is converted to volts starts with 3 s of RF off. Record again.")
    on = [p for p in pl[1:] if abs(p["mean"] - x_off) > 0.003]     # a stretch within 3 mV of the start is RF off: the zero moves a little
    if len(on) != 1:
        raise ProgramStepError("the recording holds %d steady RF levels; the card asks for one. Record again." % len(on))
    other, how = ("128" if c == "64" else "64"), "as typed"

    def err(cc):                                             # the board's reading with the line of carrier cc, against the level applied, in dB
        k = cal["carriers"][cc]
        v = (on[0]["mean"] - (x_off - cal["x0_V"]) - k["intercept_V"]) / k["slope_V_per_V"]
        return _db(v / v_applied) if v > 0 else -99.0

    if not metered:
        out("    The level is known from the generator's setting only (about 1 dB). That is too coarse to tell from it whether the carrier typed is the right one.")
    elif abs(err(other)) + 0.4 < abs(err(c)) and abs(err(other)) <= 1.0:      # the level fits the other carrier's line clearly better: asked
        out("    With the line of %s the board reads %+.2f dB against the level applied; with the line of %s, %+.2f dB."
            % (ra.CARRIERS[c]["name"], err(c), ra.CARRIERS[other]["name"], err(other)))
        pick = "64" if ask_choice(ctx, "   > Which frequency did the generator show during this recording: 1 = 63.87 MHz, 2 = 127.73 MHz: ", ("1", "2")) == "1" else "128"
        if pick != c:
            c, how = pick, "corrected at the keyboard (the carrier typed first did not fit the level)"
            vb, x_off, pl, conv, drift = volts_of(sess, cal, c, confirm=lambda mv_off: True)       # the zero was confirmed above
        else:
            how = ("as typed, although the level fits the line of the other carrier better: either the carrier typed is not the one that was set, "
                   "or one of the two lines is off. A second E14 at the other carrier tells which")
    v_board = conv(on[0]["mean"])
    off_db = _db(v_board / v_applied) if v_board > 0 else -99.0
    if abs(off_db) > 3.0:
        raise ProgramStepError("the board reads %+.1f dB against the level typed: more than 3 dB apart. The reading typed is not the level at the tee (with a meter, type "
                               "what the meter showed; the program adds the attenuator), or the level was changed during the recording. Run E14 again; the same "
                               "recording can be chosen again. If the result stays, send the bundle (py rfvd_lab.py bundle)." % off_db)
    rng = cal["carriers"][c]
    t, m, lo, hi = rs.decimate(vb, 600)
    ctx.store.data.setdefault("traces", {})["E14"] = {"t": [round(x, 4) for x in t], "m": [round(x, 5) for x in m], "lo": [round(x, 5) for x in lo],
                                                       "hi": [round(x, 5) for x in hi], "applied": v_applied, "carrier": ra.CARRIERS[c]["name"],
                                                       "from": rng["valid_from_V"], "to": rng["valid_to_V"]}
    ctx.store.save()
    p = os.path.join(ctx.store.dir, "E14_volts.csv")
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["time_s", "volts_peak_mean", "volts_peak_lowest", "volts_peak_highest"])
        w.writerows(zip(t, m, lo, hi))
    ctx.keep_recording(sess, "E14")
    return dict(_quality(chk, "e14"), chk_carrier=ra.CARRIERS[c]["name"], **dict(fixed, chk_how=how, chk_label=label_of(sess)[0], chk_applied=v_applied, chk_board=v_board,
                chk_err=round(off_db, 3),
                chk_inside="yes" if rng["valid_from_V"] <= v_applied <= rng["valid_to_V"] else "no", chk_zero=(x_off - cal["x0_V"]) * 1e3))


def _e14_charts(run, store):
    tr = (store.data.get("traces") or {}).get("E14")
    if not tr:
        return []
    series = [dict(name="highest sample of each group", x=tr["t"], y=tr["hi"], style="line"), dict(name="mean", x=tr["t"], y=tr["m"], style="line"),
              dict(name="lowest sample of each group", x=tr["t"], y=tr["lo"], style="line")]
    bands = [(min(0.0, min(tr["lo"])), tr["from"], "below the calibrated range: no valid value", "#5b6675")] if "from" in tr else []
    svg = sp.xy(series, title="First calibrated measurement, %s" % tr["carrier"], xlabel="Time from the start of the recording (s)",
                ylabel="RF amplitude at the J702 adapter (V peak)", hlines=[(tr["applied"], "applied: %s V peak" % num(tr["applied"], 4))], bands=bands,
                note="Recording converted with this board's calibration of E13. Dashed line: the level applied through the tee. With RF off the conversion does not apply.")
    return [("calibrated_measurement", "A recording of board %s converted to volts at the probe port, against the level applied" % store.board, svg)]


E14 = Experiment(
    "E14", "Make a first calibrated measurement",
    goal="Apply one level that was not a calibration point, record it, let the program convert the recording to volts with the board's calibration, and compare.",
    why="It closes the loop: the board now reports volts at the probe port. The comparison uses the same meter as the calibration, so it shows that the conversion "
        "is consistent, not that the meter is right.",
    need=["the set-up of E13, unchanged", "microSD card in the board, card reader on the PC"],
    stage=5, image="the measurement firmware loaded in E10", power="7.4 V, limit 0.50 A. No USB.", requires=["E13"], fw=MEAS, people="2", minutes=20,
    explain="Every recording that is to be converted to volts starts with 3 s of RF off: the program takes that stretch as the zero of the day. "
            "The board has one line for each carrier, so the carrier typed must be the one that was applied; with a meter on the tee the program notices when the "
            "level fits the other line clearly better, and asks. Later recordings are converted in the same way with:  py rfvd_lab.py volts",
    steps=[
        S("Set-up of E13: tee on the J702 adapter (if it was taken off, put it on as in E13 step 3). Supply on. Pick one carrier and one level between two levels of "
          "the calibration list, for example 1.5 dB above one of them (a generator that shows volts: 1.19 times a list value; what is typed in step 2 is then the dBm figure "
          "of that list value plus 1.5). Set that frequency and that level; RF output OFF.",
          R("chk_mhz", "Carrier (63.87 or 127.73)", unit="MHz", lo=60, hi=130, plausible=(60, 130)),
          warn="Never touch the centre contact of J702. This kit never sets more than +20 dBm at the tee."),
        S(START_REC + " Wait 3 s with RF off. RF on at your level for 5 s or longer; write down the meter reading (method g: the generator setting). RF off. " + STOP_REC,
          r_dark(), r_ended(),
          R("chk_read", "Meter reading at that level, as the meter showed it (method g: the generator setting)", unit="dBm", plausible=(-80, 40))),
        S("Supply output off. Card into the PC's reader. The program converts the recording.",
          *(_quality_rows("e14") + [
              R("chk_carrier", "Carrier", kind="auto"),
              R("chk_how", "Carrier taken", kind="auto", window_text="as typed", check=lambda v, values: (PASS, "") if v == "as typed" else (NOTE, "the carrier typed and the level did not fit: " + str(v)),
                on_note="the carrier typed and the level applied did not fit each other; the row says how it was settled. Report it"),
              R("chk_label", "Carrier label in the file (set on the RECORD screen; not used here)", kind="auto"),
              R("chk_applied", "Level applied at the J702 adapter", kind="auto", unit="V peak"),
              R("chk_board", "Level the board reports", kind="auto", unit="V peak"),
              R("chk_err", "Board against applied", kind="auto", unit="dB", lo=lambda v: -(0.2 if v["chk_applied"] >= 0.3 else 1.0),
                hi=lambda v: (0.2 if v["chk_applied"] >= 0.3 else 1.0), soft=True, window_text="within 0.2 dB from 0.3 V up, within 1 dB below",
                on_note="outside the window; report it with the calibration table"),
              R("chk_inside", "The level lies inside the calibrated range", kind="auto", want="yes", soft=True, on_note="outside the calibrated range the line is not tested"),
              R("chk_zero", "Change of the zero since the calibration", kind="auto", unit="mV")]),
          auto=_e14_read),
        S("RF off. Take the tee off the J702 adapter and put the 50 " + OHM + " load back on it. Card back into the board (supply still off)."),
    ],
    if_stop=RF_RULE,
    charts=_e14_charts,
    constants=lambda v, s: {"check_carrier": v.get("chk_carrier", ""), "check_level_V_peak": round(v["chk_applied"], 4), "board_reading_V_peak": round(v["chk_board"], 4),
                            "check_error_dB": round(v["chk_err"], 3)},
    present="the converted recording against the applied level (figure E14_calibrated_measurement); one line: applied, reported, difference in dB, and that both come from the same meter.",
)

PART2 = [E8, E9, E10, E11, E12, E13, E14]
