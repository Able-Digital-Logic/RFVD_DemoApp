"""The experiments of the RFVD SENSOR-D Rev A bring-up, as data (see rfvd_core.py).

Part 1 (this file, E1 to E7): board alive. Bench supply, no USB, the two firmware files that never
start the switching regulator. Windows of E1 to E5 are those of docs/BRINGUP_STEP_BY_STEP.md
(2026-11-18), which they replace; E6 and E7 come from docs/BRINGUP_STAGES.md and
Project/06_verification/BRINGUP_REV_A.md. Nothing here has been run on a board.
"""
import rfvd_board as rb
import svgplot as sp
from rfvd_core import OHM, Experiment, ProgramStepError, Reading as R, Step as S

KOHM = "k" + OHM
ONE_RULE = "supply output off, write down what you saw, stop, and send the report bundle (py rfvd_lab.py bundle)."


def _e0_check(ctx, values, out):
    """What the program can check about the kit and the PC without a board."""
    import os
    bad = []
    for key, im in ctx.man["images"].items():
        p = os.path.join(ctx.fw_dir, im["file"])
        if not os.path.exists(p) or rb.sha256_of(p).lower() != im["sha256"].lower():
            bad.append(im["file"])
    cli = ctx.args.cli or rb.find_cli()
    return {"kit_files": "correct" if not bad else "missing or changed: " + ", ".join(bad), "st_tool": "found" if os.path.exists(cli) else "not found"}


POSE = "face up above the board, the wide cable in a U-turn into J801, the narrow cable on the east side at J802"       # how the display lies when its cables are in the right way round (E4)

# ------------------------------------------------------------------ E0
HEAD_TABLE = ("**The programming head: which pin is which, and four checks**\n\n"
              "*Which spring pin is for which pad.* Look onto the tips of the spring pins with the single guide pin on the left and the pair of guide pins "
              "on the right. The upper row is then for pads 1, 3, 5 from left to right, the lower row for pads 2, 4, 6. Seen from the tips, the pattern is "
              "the mirror image of the pads on the board. The three guide pins fit the three holes beside the pads one way only.\n\n"
              "| Spring pin for pad | Signal | Pin of the head's 14-pin connector |\n|---|---|---|\n"
              "| 1 | +3V3_D of the board: the target voltage T_VCC, an input of the ST-LINK. The ST-LINK does not power the board | 3 |\n"
              "| 2 | SWDIO | 4 |\n"
              "| 3 | NRST | 12 |\n"
              "| 4 | SWCLK | 6 |\n"
              "| 5 | GND | 5 or 7 (both are GND) |\n"
              "| 6 | not connected | none |\n\n"
              "Pin numbers: ST user manual UM2910 Rev 5, Table 4 and Figure 6. Pins 1, 2 and 9 stay unconnected (ST: 'Do not connect on target'); "
              "pins 8, 10, 11, 13 and 14 are not used on this board. Looking onto the pins of the head's connector, pin 1 carries the pin-1 mark "
              "(a small triangle or a 1); pins 1, 3, 5 ... 13 form one row and pins 2, 4, 6 ... 14 the other, with pin 2 opposite pin 1.\n\n"
              "*The four checks.* The ST-LINK stays unplugged from the PC.\n\n"
              "- **(a)** Flat cable unplugged from the head, meter on continuity. Each spring pin beeps to its own pin of the head's connector and to no other "
              "of the 14 pins (the spring pin for pad 5: to pin 5, to pin 7, or to both); the spring pin for pad 6 beeps to none. "
              "No two spring pins beep to each other. Two needles help on the fine pins.\n"
              "- **(b)** On the ST-LINK the numbers 1 and 2 are printed at one end of its 14-pin connector, the end next to the gold pad marked GND. "
              "Plug the flat cable into the ST-LINK and into the head. The edge of the ribbon that leaves the ST-LINK at that end must arrive at the end of "
              "the head's connector where pin 1 is.\n"
              "- **(c)** Cable still plugged in, meter on resistance. First touch the two meter tips together and note that reading. "
              "From the spring pin for pad 5 to the gold pad marked GND: less than 2 " + OHM + " above it.\n"
              "- **(d)** Cable still plugged in. Between any two of the six spring pins (15 pairs), once the reading is steady: above 10 " + OHM + "; OL counts. "
              "A lower reading that check (a) did not show: the plug is not on all 14 pins, or the fault is in the cable or the ST-LINK.\n\n"
              "If the plug can go into the head's connector more than one way (no shroud around its pins): every time the cable is plugged in, "
              "check that the plug covers all 14 pins and repeat (b), (c) and (d).")

E0 = Experiment(
    "E0", "Prepare the PC and the programming head",
    goal="Have the PC, the programs and the programming head ready and checked before a board is touched.",
    why="A wrongly wired programming head can short the board's 3.3 V rail. It is checked on the bench, with no board.",
    need=["PC with Windows", "Python 3.8 or newer (python.org; tick 'Add to PATH')", "STM32CubeProgrammer (free, st.com)", "ST-LINK V3 MINIE, its flat cable, the programming head (the block with six spring pins, also called pogo head)", "multimeter", "two sewing needles or fine probe tips"],
    stage=0, power="none. No board is involved.", people="1 or 2", minutes=30,
    steps=[
        S("Copy the whole kit folder to the PC, into a short path such as C:\\RFVD_kit, and start this experiment from its 'tools' folder. The program compares the kit's files with their checksums "
          "and looks for the ST programmer tool.",
          R("kit_files", "Kit files against their checksums", kind="auto", want="correct", on_fail="A firmware file is missing or changed. Copy the kit again from its zip file."),
          R("st_tool", "ST programmer command-line tool", kind="auto", want="found", soft=True,
            on_note="install STM32CubeProgrammer (st.com), plug the ST-LINK into the PC once so that Windows installs its driver, and run E0 again before E4. "
                    "E1 to E3 work without it. If it is installed in an unusual place, add  --cli  and the path of STM32_Programmer_CLI.exe once"),
          auto=_e0_check),
        S("Unplug the ST-LINK from the PC. Check the programming head with the box 'The programming head' under this card: find which spring pin is for which pad, "
          "then do the four checks (a) to (d) in order and tick each one. "
          "On the board the J901 pads sit in two rows of three: the row nearer the board edge holds pads 1, 3, 5 from west to east, the inner row holds 2, 4, 6.",
          R("head", "All four checks of the programming head are right", kind="yn", want="y",
            on_fail="Do not use this head on a board. Fix the wiring and do all four checks again. If the head has no guide pins, or its connector has no pin-1 mark, "
                    "or check (d) reads low although (a) was right: send a photo of the head and the cable, and the readings.")),
        S("Rehearse once without a board, in a second terminal:  py rfvd_lab.py --sim E1   (type invented readings), and then   py rfvd_lab.py --sim report",
          R("rehearsal", "The rehearsal ran and a report marked SIMULATED opened", kind="yn", want="y", soft=True, on_note="send the text the program printed")),
    ],
    blank=HEAD_TABLE,
    if_stop="do not start E4 until this passes. E1 to E3 need no PC and can go ahead.",
    present="nothing to show; say that the tools were checked before the boards were touched.",
)


# ------------------------------------------------------------------ E1
def _res(key, where):
    return [R(key + "_a", where, unit=OHM, lo=100, on_fail="A reading below 100 " + OHM + " means a short on this rail. Do not power the board."),
            R(key + "_b", where.split(" (")[0] + ", probes swapped", unit=OHM, lo=100, on_fail="A reading below 100 " + OHM + " means a short on this rail. Do not power the board.")]


E1 = Experiment(
    "E1", "Look at the board and measure it with no power",
    goal="Find a solder bridge or a shorted supply rail before any power is applied.",
    why="First of all: a short found now costs nothing. Found with power on, it can burn a part.",
    need=["wrist strap and ESD mat", "phone camera", "magnifier", "nibbler or fine saw, small file", "multimeter"],
    stage=1, power="none. Nothing is connected to the board.", people="2 (one works, one reads the card and types)", minutes=30,
    steps=[
        S("Wrist strap on, board on the mat. Photograph both sides before you touch anything else. The sheet BOARD_TRAVELER.md of this kit is the board project's own "
          "longer list for receipt and inspection; read its sections A to C once. This card holds the minimum.",
          R("photos", "Both sides photographed", kind="yn", want="y", soft=True, on_note="take the photos now")),
        S("With the magnifier look at U401 (large square MCU), U1101 (charger), U1001 (small ADC near the centre) and J801 "
          "(40-pin display connector) for solder bridges, and at the whole board for a missing part or a part fitted the wrong way round.",
          R("defect", "Any bridge, missing part or reversed part", kind="yn", want="n", on_fail="Do not power this board. Photograph the place.")),
        S("Look at the pads of U702, near the top edge between the two gold RF connectors. They are bare unless the team has soldered the part.",
          R("u702", "U702 is fitted", kind="yn")),
        S("Cut the four tabs to the panel rails with the nibbler or saw and file the stubs flat. Never snap them. "
          "Then look at the parts nearest the tabs: C1311, C1302, C201, C1303, C1304, C604, C302.",
          R("tabs", "Tabs cut and those parts undamaged", kind="yn", want="y", on_fail="Photograph the damaged part.")),
        S("Meter on resistance. Black probe on a ground pad: TP505 on the top side, TP202 or TP901 on the bottom side. "
          "Measure each point, wait until the reading is steady, then swap the two probes and measure again. Type the value in ohms: 8300, 8.3k and 1.2M are understood; "
          "type OL if the meter shows open. A short reads a few ohms; any reading below 100 " + OHM + " stops the card.",
          *(_res("r_tp1402", "TP1402 (top, VBAT_PACK)") + _res("r_vsys", "C1309 marked pad (bottom, VSYS)") + _res("r_tp1301", "TP1301 (bottom, +3V3_D)")
            + _res("r_tp201", "TP201 (top, +5V_A)") + _res("r_tp504", "TP504 (top, +3V0_REF)") + _res("r_tp1303", "TP1303 (top, +3V3_A_PRE)")
            + _res("r_tp1105", "TP1105 (bottom, VBUS)"))),
    ],
    if_stop="do not power the board. Photograph it, write down the reading, and send the report bundle (py rfvd_lab.py bundle).",
    present="the two photos of the bare board; one line: no shorts on 7 rails.",
)


# ------------------------------------------------------------------ E2
def _e2_charts(run, store):
    v = run["values"]
    pts = [(3.0, v.get("i_3v0")), (6.0, v.get("i_6v0")), (7.4, v.get("i_7v4"))]
    pts = [(a, b) for a, b in pts if isinstance(b, (int, float))]
    if len(pts) < 2:
        return []
    svg = sp.xy([dict(name="board %s, no firmware" % store.board, x=[p[0] for p in pts], y=[p[1] for p in pts], style="both")],
                title="Supply current at first power", xlabel="Supply voltage (V)", ylabel="Supply current (mA)",
                hlines=[(139, "model limit at 7.4 V: 139 mA")], note="Current-limited bench supply on the pack connector; no display, no USB.")
    return [("first_power", "Supply current at the three first-power steps", svg)]


E2 = Experiment(
    "E2", "Build the pack harness and apply first power",
    goal="Power the board from a current-limited supply in three steps and see that it draws what a healthy board draws.",
    why="The supply's current limit protects the board while nothing is known about it yet. A battery has no such limit.",
    need=["bench supply with a current limit that can be set to 20 mA", "multimeter", "Molex Pico-Lock pigtail for J1401",
          "two 1 k" + OHM + " 1 % resistors, one 10.0 k" + OHM + " 1 % resistor", "soldering iron, heat-shrink tube or tape, two clip leads",
          "four standoffs for the corner holes, 15 mm or taller"],
    stage=1, power="bench supply on the harness. No USB. No display. No battery pack.", requires=["E1"], people="2", minutes=45,
    explain="The harness makes the supply look like the two-cell battery: plus, minus, a mid-point made by two equal resistors, "
            "and a 10 k" + OHM + " resistor in place of the pack's temperature sensor.",
    steps=[
        S("Plug the bare pigtail into J1401 (bottom side); nothing else is connected. Find the wires with the meter: the wire that reads below 1 " + OHM
          + " to TP202 is pin 3. The pins sit in a row 1-2-3-4 and pin 1 is at the end marked in the bottom picture; pin 1 reads below 1 " + OHM
          + " to either pad of the fuse F1401. Label the four wires. Unplug the pigtail.",
          R("wires", "All four wires identified and labelled", kind="yn", want="y"),
          warn="Do not trust wire colours. Swapping plus and minus can damage the cell-protection circuit."),
        S("Build the harness: pin 1 to supply plus. Pin 3 to supply minus. Two 1 k" + OHM + " resistors in series from pin 1 to pin 3, their junction on pin 2. "
          "The 10.0 k" + OHM + " resistor from pin 4 to pin 3. Solder the joints and cover every one with heat-shrink or tape: no bare wire may touch the board or the bench."),
        S("Harness NOT plugged into the board. Supply 7.4 V, current limit 20 mA, output on. Measure at the harness plug.",
          R("h_v13", "Pin 1 to pin 3", unit="V", lo=7.3, hi=7.5, on_fail="The harness is not built as the card says. Output off, put it right and start E2 again; the board has not been powered."),
          R("h_v23", "Pin 2 to pin 3 (3.7 V expected)", unit="V", lo=lambda v: v["h_v13"] / 2 - 0.1, hi=lambda v: v["h_v13"] / 2 + 0.1, window_text="half of the pin 1 to 3 reading, within 0.1 V", on_fail="The harness is not built as the card says. Output off, put it right and start E2 again; the board has not been powered."),
          R("h_i", "Current shown by the supply (about 3.7 mA)", unit="mA", lo=3.0, hi=4.5, soft=True, plausible=(0, 1000),
            on_note="a supply whose display cannot show a few mA reads 0 here; carry on")),
        S("Output off. Meter on resistance.",
          R("h_r43", "Pin 4 to pin 3", unit=KOHM, lo=9.9, hi=10.1, on_fail="The harness is not built as the card says. Output off, put it right and start E2 again; the board has not been powered.")),
        S("Disconnect the harness from the supply and plug it into J1401. Meter on resistance.",
          R("h_minus", "Supply minus lead to TP202", unit=OHM, hi=1.0, on_fail="The harness is not built as the card says. Output off, put it right and start E2 again; the board has not been powered."),
          R("h_plus", "Supply plus lead to TP202, steady reading", unit=OHM, lo=100, on_fail="The harness is not built as the card says. Output off, put it right and start E2 again; the board has not been powered.")),
        S("Supply output still off. Mount the board on the four standoffs, top side up. The plug sits underneath; the wires and the resistors lie beside the board, "
          "not under it. From now on the board stays this way up whenever the supply is on. Connect the harness to the supply."),
        S("Set 3.0 V and a 20 mA limit BEFORE switching the output on. Output on. Wait 60 s. A limit is reached when the supply's CC lamp lights or its voltage "
          "reading falls below the set value. Only if that happens here and nothing is warm: output off, set the limit to 50 mA, output on, once.",
          R("retry_3v0", "The 20 mA limit was reached and the one retry at 50 mA was used", kind="yn", want="n", soft=True, on_note="the single retry at 50 mA was used; report it"),
          R("i_3v0", "Current at 3.0 V (a few mA expected; type 0 if the supply shows 0)", unit="mA", plausible=(1.0, 1000),
            hi=lambda v: 49.9 if v.get("retry_3v0") == "y" else 19.9, window_text="below the limit that is set: 20 mA, or 50 mA after the one retry",
            on_fail="The limit was reached. Do not raise it."),
          R("warm_3v0", "Any part warm to the touch", kind="yn", want="n")),
        S("Output off. Set 6.0 V and a 100 mA limit. Output on. Wait 60 s.",
          R("i_6v0", "Current at 6.0 V", unit="mA", hi=99.9, plausible=(2.0, 1000), window_text="below the 100 mA limit", on_fail="The limit was reached. Do not raise it."),
          R("v_6v0", "TP1402 (top) at 6.0 V", unit="V", lo=5.8, hi=6.2),
          R("warm_6v0", "Any part hot (above about 50 " + "°C)", kind="yn", want="n")),
        S("Output off. Set 7.4 V and a 150 mA limit. Output on. Wait 60 s. Never go above 8.4 V.",
          R("i_7v4", "Current at 7.4 V", unit="mA", hi=139, soft_hi=149.9, plausible=(2.5, 1000), on_fail="The 150 mA limit was reached. Do not raise it.",
            on_note="above the 139 mA of the model for a running board, below the limit: carry on and report it"),
          R("rising", "Current still rising after 60 s", kind="yn", want="n"),
          R("warm_7v4", "Any part hot (above about 50 °C)", kind="yn", want="n")),
    ],
    if_stop="supply output off. Do not raise a current limit that was reached (the one retry of step 7 apart). Photograph both sides, write down the reading, and send the report bundle.",
    charts=_e2_charts,
    constants=lambda v, s: {"current_at_7.4V_no_firmware_mA": v["i_7v4"]},
    present="the chart of supply current against voltage (figure E2_first_power), with the model limit line.",
)


# ------------------------------------------------------------------ E3
def _e3_charts(run, store):
    v, res = run["values"], run["verdicts"]
    rows = []

    def row(key, label, lo, hi, unit="V"):
        if isinstance(v.get(key), (int, float)):
            rows.append(dict(label=label, value=v[key], lo=lo, hi=hi, unit=unit, verdict=res.get(key, "pass")))

    if isinstance(v.get("v_supply"), (int, float)):
        row("v_tp1402", "VBAT_PACK (TP1402)", v["v_supply"] - 0.2, v["v_supply"] + 0.02)
    row("v33", "+3V3_D (J901 pad 1)", 3.267, 3.333)
    row("v5a", "+5V_A (TP201)", 4.839, 5.143)
    row("vref", "+3V0_REF (TP504)", 2.997, 3.003)
    if isinstance(v.get("v33"), (int, float)):
        row("vpre", "+3V3_A_PRE (TP1303)", v["v33"] - 0.137, v["v33"])
    row("vsync", "BUCK_SYNC (TP1302)", None, 0.2)
    row("v_eref", "EREF_RAW (TP503)", 1.0, 1.2)
    if not rows:
        return []
    return [("rails", "Supply rails of board %s against their design windows (green band)" % store.board,
             sp.windows(rows, title="Supply rails at 7.4 V", note="Each row has its own scale: the green band is the allowed window, the bar is the reading."))]


E3 = Experiment(
    "E3", "Measure the supply rails",
    goal="Check that every regulator on the board gives its design voltage.",
    why="Every later step depends on these voltages. Two of them have a hard limit above which parts are damaged.",
    need=["multimeter (a bench meter for the 3.000 V reference; a handheld meter works with a note)", "bench supply and harness from E2"],
    stage=1, power="7.4 V, limit 150 mA, from E2 (0.50 A if this card is repeated on a board that has firmware). No USB. No display.",
    requires=["E2"], people="2", minutes=15,
    steps=[
        S("Supply at 7.4 V, 150 mA limit, output on. Black probe on TP505 (top side). First reading: red probe on the supply's plus terminal. "
          "Use this one meter for every reading of the card, not the supply's own display. Every point after that is on the top side.",
          R("v_supply", "Supply voltage with the meter, at the supply's plus terminal", unit="V", lo=7.3, hi=7.5)),
        S("Measure the rails in this order. J901 pad 1 is marked in the top picture: do not bridge it to the pad beside it.",
          R("v_tp1402", "TP1402, VBAT_PACK", unit="V", lo=lambda v: v["v_supply"] - 0.2, hi=lambda v: v["v_supply"] + 0.02,
            soft_lo=lambda v: v["v_supply"] - 0.2, soft_hi=lambda v: v["v_supply"] + 0.15,
            window_text="from 0.2 V below the supply reading to 0.02 V above it", soft_text="up to 0.15 V above the supply reading",
            on_note="TP1402 cannot be above the supply. The two readings were taken with different meters, or the supply moved: read both again with one meter and report it",
            on_fail="More than 0.2 V is lost between the supply and TP1402, or the reading is far above the supply reading."),
          R("v33", "J901 pad 1, +3V3_D", unit="V", lo=3.267, hi=3.333, stop_hi=3.6),
          R("v5a", "TP201, +5V_A", unit="V", lo=4.839, hi=5.143, stop_lo=4.75, stop_hi=5.25),
          R("vref", "TP504, +3V0_REF", unit="V", lo=2.997, hi=3.003, soft_lo=2.98, soft_hi=3.02,
            on_note="inside the handheld-meter window; a bench meter must check it again"),
          R("vpre", "TP1303, +3V3_A_PRE", unit="V", lo=lambda v: v["v33"] - 0.137, hi=lambda v: v["v33"] + 0.003,
            window_text="0 to 0.137 V below the J901 pad 1 reading"),
          R("vsync", "TP1302, BUCK_SYNC", unit="V", hi=0.2, on_fail="This line must stay low: it starts the switching regulator.")),
        S("Only if U702 was on the board in E1. Without U702 these two points float, and the program does not ask for them.",
          R("v_eref", "TP503, EREF_RAW", unit="V", lo=1.0, hi=1.2, when=lambda v: v.prev("E1", "u702") == "y", when_text="only with U702"),
          R("v_venv", "TP501, VENV_RAW", unit="V", lo=lambda v: v["v_eref"] - 0.05, hi=lambda v: v["v_eref"] + 0.05,
            window_text="within 0.05 V of the TP503 reading", when=lambda v: v.prev("E1", "u702") == "y", when_text="only with U702")),
    ],
    if_stop=ONE_RULE,
    charts=_e3_charts,
    constants=lambda v, s: {"+3V3_D_on_LDO_V": v["v33"], "+5V_A_V": v["v5a"], "+3V0_REF_V": v["vref"], "drop_to_+3V3_A_PRE_mV": round((v["v33"] - v["vpre"]) * 1000, 1)},
    present="the rail chart (figure E3_rails): each reading inside its green window.",
)


def _e4_state(ctx, values, out):
    """Whether firmware is on the board already, from the board's record (not from memory). After an E4 that was not
    finished the record cannot tell whether programming was started, so the operator is asked."""
    runs = ctx.store.runs_of("E4")
    done = any(r["values"].get("verified") == "y" for r in runs) or bool(ctx.store.data.get("image"))
    if done or not runs:
        out("    By the record of board %s: %s." % (ctx.store.board, "firmware was programmed before" if done else "no firmware yet"))
        return {"fw_before": "y" if done else "n"}
    out("    E4 was started before on board %s and did not end with a pass. The record cannot tell whether the board has firmware." % ctx.store.board)
    while True:
        a = ctx.asker.line("   > Was 'Start Programming' clicked for this board at any time (y/n; if you are not sure: n): ").strip().lower()
        if a == "q":
            raise ProgramStepError("stopped by the operator")
        if a in ("y", "yes", "n", "no"):
            break
        out("     Type y or n.")
    if a.startswith("y"):
        out("    The board is taken as one that has firmware: limit 0.50 A, and no current reading in step 3.")
    return {"fw_before": "y" if a.startswith("y") else "n"}


def _e4_done(ctx, values, out):
    """Programming by hand has ended with 'Download verified': the board's record now names the bench firmware."""
    if values.get("verified") == "y":
        ctx.note_image("bench")
    return {}


def _e4_file(ctx, values, out):
    import os
    im = ctx.man["images"]["bench"]
    p = os.path.abspath(os.path.join(ctx.fw_dir, im["file"]))
    good = os.path.exists(p) and rb.sha256_of(p).lower() == im["sha256"].lower()
    out("    The file to program:  %s" % p)
    return {"file_sum": "correct" if good else "missing or changed"}


# ------------------------------------------------------------------ E4
E4 = Experiment(
    "E4", "Connect the display and load the bench firmware",
    goal="Get a running processor and a lit screen.",
    why="The screen then shows the board's own readings, so the next checks need no debugger.",
    need=["display NHD-2.4-240320AF-CSXP-CTP", "ST-LINK V3 MINIE with its short flat cable and the pogo head for J901",
          "PC with STM32CubeProgrammer", "the file firmware/bringup_bench.hex from this kit", "Kapton tape; a thermocouple if you have one",
          "a clip lead for the ST-LINK's ground, if your programming head has one"],
    stage=1, image="none yet; this experiment loads bringup_bench.hex", power="7.4 V. Limit 150 mA until programming, then 0.50 A. No USB.",
    requires=["E0", "E3"], people="2 (one holds the pogo head, one works the PC)", minutes=40,
    explain="The firmware file in this kit keeps the 3.3 V rail on the linear regulator and never starts the switching regulator. "
            "With it a reset, a reflash or a power cut cannot harm the board. Flash no other file. "
            "The six J901 pads: 1 = +3V3_D (the probe only senses it), 2 = SWDIO, 3 = NRST, 4 = SWCLK, 5 = GND, 6 = not connected.",
    steps=[
        S("Supply output OFF. Wait 10 s. If you have a thermocouple: cover the whole top of U1302 (bottom side) with Kapton tape, past its edges on all sides, "
          "tape the tip onto the middle of that patch and tape its lead to the board so that the tip cannot slide. Put the board back on its standoffs. "
          "If your programming head has a ground clip lead, clip it to the supply's minus terminal now, while the output is off.",
          R("fw_before", "Firmware already on this board (y = yes)", kind="auto"),
          auto=_e4_state, warn="A bare thermocouple tip must never touch the pins of a part."),
        S("Put Kapton tape or paper between the back of the display and the board. Lay the display face up above the board with its cable edge toward the south edge, "
          "a little north of J801. Each cable leaves the display toward the south, makes a U-turn downward and comes back north into its connector. "
          "The narrow cable is then on the east side, at J802, and does not cross the wide one. "
          "Look at each cable before it goes in: the row of bare metal stripes at its end must face up, away from the board; the other face is a plain backing. "
          "First the narrow cable (6 contacts) into J802, from the south; if J802 has a small slider, pull it out first and push it back after the cable is in. "
          "Then the wide cable (40 contacts) into J801, from the south: lift the bar at the back of J801 (its north side), push the cable in fully and squarely, press the bar down. "
          "Do this with the display's cable edge lifted a little: once the display lies flat, the first part of the wide cable covers J801. "
          "Keep the U-turn of the wide cable short: bare board must stay visible between the turn and the buttons on the south edge, so that the J901 pads stay free.",
          R("cables", "Both cables seated without force; their metal stripes faced up as they went in", kind="yn", want="y",
            on_fail="Do not force a cable. If the metal stripes of a cable face the board, the display lies the wrong way: take the cable out and lay the display as the step says. Send a photo if unsure."),
          warn="Never plug or unplug a display cable with the supply on. Never lay the display beside the board and push the cables straight in: "
               "J801 grips both faces of the wide cable, so it would connect with every signal on the wrong pin. J801 gives no sign of that, and neither does the current of step 3."),
        S("A board with no firmware yet: supply 7.4 V, limit still 150 mA, output on, read the current. "
          "Then output off, set the limit to 0.50 A, output on. "
          "A board that already has firmware (this card is being repeated): set the limit to 0.50 A first, then output on; there is no reading in this row.",
          R("i_disp", "Current with the display connected, no firmware", unit="mA", lo=lambda v: v.prev("E2", "i_7v4") - 10, hi=lambda v: v.prev("E2", "i_7v4") + 10,
            window_text="within 10 mA of the 7.4 V reading of E2",
            on_fail="Something changed when the display was connected. If the screen is lit, firmware is on this board already and it draws more for that reason: "
                    "run E4 again and answer y when the program asks whether programming was started.",
            when=lambda v: v.get("fw_before") == "n", when_text="only on a board with no firmware", plausible=(0.5, 1000))),
        S("Plug the ST-LINK into the PC (this USB cable goes to the ST-LINK, never to the board). Hold the programming head on the J901 pads "
          "(pad 1 is marked in the top picture; the three guide holes let the head fit one way only). Hold it steady until the PC has finished."),
        S("In STM32CubeProgrammer choose ST-LINK, Port SWD, Frequency 1000 kHz, Mode Under reset, Reset mode Hardware reset. Click Connect: the tool reports an "
          "STM32H7 with device ID 0x450. Open Erasing & Programming, browse to the file whose full path the program prints, tick Verify programming and Run after programming.",
          R("file_sum", "Checksum of the kit's bringup_bench.hex", kind="auto", want="correct",
            on_fail="The file in the kit's folder 'firmware' is not the kit's file. Do not program. Copy the kit again from its zip file."),
          R("dev_id", "The tool shows device ID 0x450", kind="yn", want="y",
            on_fail="Check that J901 pad 1 reads 3.3 V. Reseat the head and hold it flat. Lower the frequency. Try Mode Normal. If it still fails, stop."),
          R("file_ok", "A second person compares the file path in the programmer with the path the program printed: the same", kind="yn", want="y",
            on_fail="Do not program. Browse to the file the program printed."),
          auto=_e4_file, warn="Never open the OB (option bytes) page."),
        S("Check that the supply limit is 0.50 A. Click Start Programming. Wait for 'Download verified successfully'. Click Disconnect.",
          R("verified", "'Download verified successfully' was shown", kind="yn", want="y",
            on_fail="Programming did not finish. Check that the head sits flat on J901 and that the supply shows 7.4 V with the 0.50 A limit, then run E4 again; "
                    "when the program asks whether programming was started, answer y.")),
        S("The screen lights within a few seconds. If it stays dark: supply output off, and check how the display lies: " + POSE + ". "
          "If it lies so, output on once more. If it lies otherwise, leave the output off and stop.",
          R("lit", "The screen is lit", kind="yn", want="y",
            on_fail="Wait 10 s (the start is 5 s late if the 32 kHz crystal does not run) and press RECORD once. Still dark: output off. Check first how the display lies ("
                    + POSE + "). If it lies otherwise, leave the output off and send a photo. If it lies so, reseat both display cables the same way round. "
                    "If it is still dark, note the supply current and the J901 pad 1 voltage, and run 'py rfvd_lab.py bundle' with the board powered: the program reads the board's own log."),
          R("i_on", "Supply current, screen on (model: 0.15 to 0.31 A)", unit="A", hi=0.35, stop_hi=0.35, plausible=(0, 3)), auto=_e4_done),
        S("Do not touch the board for 60 s: the screen switches itself off. That is normal; a press on RECORD or MARK wakes it.",
          R("i_off", "Supply current, screen off (model: 0.06 to 0.22 A)", unit="A", hi=0.35, stop_hi=0.35, plausible=(0, 3))),
    ],
    if_stop=ONE_RULE,
    constants=lambda v, s: {"current_screen_on_A": v["i_on"], "current_screen_off_A": v["i_off"]},
    present="a photo of the lit screen; the two supply currents against the model range.",
)


# ------------------------------------------------------------------ E5
E5 = Experiment(
    "E5", "Check the screen, the buttons, the sensors and the battery reading",
    goal="See that display, touch, buttons, both temperature sensors and the charger chip work, and that the board reads its own supply voltage correctly.",
    why="Everything here is read from the screen, so it tests many parts with almost no risk.",
    need=["multimeter", "thermometer for the room", "thermocouple or infrared thermometer for U1302", "phone camera"],
    stage=1, image="bringup_bench.hex", power="7.4 V, limit 0.50 A. No USB.", requires=["E4"], people="2", minutes=30,
    explain="Buttons: MARK short press moves to the next tile, RECORD short press opens it, MARK held 1.5 s goes back. "
            "The screen sleeps after 60 s; the press that wakes it does nothing else.",
    steps=[
        S("Wake the screen. Look at it.",
          R("menu", "MAIN MENU with five tiles RECORD (red), PAST, CAL, STATUS, SELF; text upright and sharp", kind="yn", want="y",
            on_fail="If the picture is white, striped or mirrored: photograph it. Do not reseat a cable with the power on.")),
        S("Press MARK until STATUS is highlighted, press RECORD to open it, hold MARK 1.5 s to go back.",
          R("buttons", "The highlight moves one tile per press, STATUS opens, MARK held goes back", kind="yn", want="y")),
        S("Tap the STATUS tile with a finger.",
          R("touch", "STATUS opens on the tap", kind="yn", want="y", soft=True, on_note="touch is wrong or dead: carry on with the buttons and write down how the tap went wrong"),
          R("touch_note", "If the tap was wrong, how (wrong tile, left and right swapped, nothing)", kind="text")),
        S("On STATUS read the first line. Measure TP1402 with the meter: black probe on TP505, red probe on TP1402. Both points are clear of the display.",
          R("dmm_1402", "TP1402 with the meter", unit="V", lo=7.0, hi=7.6, soft=True, on_note="check that the supply is set to 7.4 V; carry on"),
          R("scr_batt", "Battery voltage on the screen", unit="V", lo=lambda v: v["dmm_1402"] - 0.07, hi=lambda v: v["dmm_1402"] + 0.07,
            window_text="within 0.07 V of the meter", soft=True,
            on_note="if the screen shows 'Battery --% 0.00 V' the charger chip does not answer: no harm, finish this experiment and report it"),
          R("tag", "The tag at the right of that line reads ON BATT", kind="yn", want="y", soft=True,
            on_note="write down what the tag reads. LOW! or CRITICAL with a correct voltage: check that the supply is in constant-voltage mode at 7.4 V; "
                    "CRITICAL stays until the board has been switched off and on; if the tag comes back, stop")),
        S("Read the temperature lines of STATUS and the room thermometer. Judge the steady value: a reading may jump for a moment.",
          R("t_room", "Room temperature", unit="°C", lo=10, hi=35, soft=True, plausible=(5, 45)),
          R("t_board", "Board", unit="°C", lo=lambda v: v["t_room"] - 3, hi=lambda v: v["t_room"] + 15, window_text="from 3 below to 15 above the room", soft=True),
          R("t_air", "Air", unit="°C", lo=lambda v: v["t_room"] - 3, hi=lambda v: v["t_room"] + 15, window_text="from 3 below to 15 above the room", soft=True),
          R("t_pack", "Pack (24 expected with the 10 k" + OHM + " resistor)", unit="°C", lo=22, hi=26, soft=True,
            on_note="check the 10 k" + OHM + " harness resistor with the supply off (plugged into the board it reads about 7.5 k" + OHM + "); then carry on")),
        S("Read the rest of STATUS.",
          R("status_rest", "'SD: not in this image', 'Last error: none', five lines ending in MODEL, last line 'Bench display: LDO, buck off'", kind="yn", want="y", soft=True,
            on_note="photograph the STATUS screen")),
        S("Go back and open SELF. Press MARK once, then RECORD (or tap RUN). The screen cuts each row after 26 characters.",
          R("st_power", "POWER row: WARN, 'LDO ok buck skipped'", kind="yn", want="y", soft=True, on_note="photograph the row"),
          R("st_temps", "TEMPS row: PASS", kind="yn", want="y", soft=True, on_note="photograph the row"),
          R("st_bq", "BQ25798 row: PASS, 'ID 0x19', and a mV figure that matches the meter", kind="yn", want="y", soft=True,
            on_note="WARN with 'check TS' points at the 10 k" + OHM + " resistor; photograph the row"),
          R("st_skip", "PSRAM, SD, AD7380, MCU ADC rows: SKIP, 'not in this image'", kind="yn", want="y", soft=True, on_note="photograph the rows"),
          R("st_disp", "ST7789 row: PASS", kind="yn", want="y", soft=True, on_note="photograph the row"),
          R("st_touch", "FT5426 touch row: PASS, 'ID 0x54'", kind="yn", want="y", soft=True, on_note="photograph the row")),
        S("Hold RECORD and MARK together for 3 s: SERVICE opens.",
          R("sv_fw", "The FW line reads rfvd-rev6-0.1.0", kind="yn", want="y", soft=True, on_note="write down the line"),
          R("sv_rev", "The line 'DEV 0x450 REV 0x2003' reads exactly so", kind="yn", want="y", soft=True, on_note="write down DEV and REV as shown"),
          R("sv_touch", "The 'Touch raw' numbers follow your finger on the glass", kind="yn", want="y", soft=True, on_note="write down what the numbers do"),
          R("sv_err", "'I2C err 0' and 'Btn drops 0'", kind="yn", want="y", soft=True, on_note="write down both counts"),
          R("screens", "STATUS, SELF-TEST and SERVICE screens photographed", kind="yn", want="y", soft=True, on_note="take the photos now")),
        S("Leave the board running for 10 minutes; wake the screen when it sleeps. Then read the temperature of U1302 (bottom side, east edge): from the "
          "thermocouple, or with an infrared thermometer from below without turning the board. With neither, skip the reading with Enter. Do not touch U1302: it is hot.",
          R("soak", "No reset and no flicker in 10 minutes", kind="yn", want="y",
            on_fail="A screen that goes dark and stays dark: above 70 \u00b0C board temperature the firmware keeps it off until the board is below 65 \u00b0C. "
                    "Output off, let it cool, reseat the display cables with the output off, try once more."),
          R("t_u1302", "U1302 temperature (model: 15 to 31 above the room)", unit="°C", optional=True, hi=lambda v: v["t_room"] + 60,
            window_text="not more than 60 above the room", on_fail="The regulator runs far hotter than the model."),
          R("t_method", "Thermocouple or infrared", kind="text")),
    ],
    if_stop=ONE_RULE,
    constants=lambda v, s: {"battery_reading_minus_meter_V": round(v["scr_batt"] - v["dmm_1402"], 3) if isinstance(v.get("scr_batt"), float) else "not read",
                            "U1302_rise_above_room_C": round(v["t_u1302"] - v["t_room"], 1) if isinstance(v.get("t_u1302"), float) else "not read"},
    present="photos of the menu, STATUS and SELF-TEST screens; battery reading against the meter; U1302 temperature rise against the model range.",
)


# ------------------------------------------------------------------ E6
RESET_TEXT = {0: "power-on", 1: "reset pin", 2: "software", 3: "watchdog", 4: "brown-out"}
MODE_TEXT = {0: "start-up, linear regulator", 1: "RECORD, linear regulator", 2: "SCREEN, SWITCHING REGULATOR", 3: "changing"}


def _e6_read(ctx, values, out):
    b = ctx.need_board()
    snap = ctx.retry(lambda: b.snapshot("bench", strict=False), "read the board")
    a, p = snap["g_bringup_3a"], snap["g_bringup_3b"]
    out("    Read once. Waiting 10 s to see the board's clock advance ...")
    ctx.sleep(10)
    a2 = ctx.retry(lambda: b.snapshot("bench", strict=False), "read the board again")["g_bringup_3a"]
    import os
    from rfvd_core import Store
    for other in ("1", "2"):
        if other != ctx.store.board and os.path.exists(os.path.join(ctx.store.root, "board_%s" % other, "results.json")):
            if Store(ctx.store.root, other).data.get("uid") == a["uid"]:
                raise RuntimeError("this board answers with the serial number recorded for board %s. It is that board: use  --board %s" % (other, other))
    ctx.store.data["uid"] = a["uid"]
    ctx.store.save()
    live = b.link.kind != "file"                      # a memory file saved by hand holds one moment only
    o = {"rtc_step": a2["rtc_seconds"] - a["rtc_seconds"]} if live else {}
    o.update({
        "uid": a["uid"], "sysclk": a["sysclk_hz"] / 1e6, "hclk": a["hclk_hz"] / 1e6, "dev_id": "0x%03X" % (a["dev_rev"] & 0xFFF),
        "rev_id": "0x%04X" % (a["dev_rev"] >> 16), "reset": RESET_TEXT.get(a["reset_cause"], str(a["reset_cause"])), "hse": a["hse_ready"],
        "hsi": a["hsi_on"], "csi": a["csi_on"], "lse": a["lse_ready"],
        "mode": MODE_TEXT.get(p["mode"], str(p["mode"])), "mode_n": p["mode"], "sync_pin": p["buck_sync_pin"], "chg_started": p["charger_started"],
        "chg_allowed": p["charge_allowed"], "chg_rc": p["charger_init_rc"], "chg_read_rc": p["charger_read_rc"],
        "buck_pg": p["buck_pg_pin"], "pg_faults": p["pg_faults"],
        "tmp_ok": p["tmp117_ok"], "tmp": p["tmp117_centi_c"] / 100.0, "v5a": p["v5a_mv"] / 1000.0,
    })
    if p["charger_init_rc"] == 0 and p["charger_read_rc"] == 0:      # the charger's own readings count only if it answered
        o.update({"vbat": p["vbat_mv"] / 1000.0, "vsys": p["vsys_mv"] / 1000.0, "vbus": p["vbus_mv"] / 1000.0, "ibat": p["ibat_ma"]})
    return o


def _e6_compare(ctx, values, out):
    o = {}
    if values.get("vbat") and values.get("m_1402"):
        o["vbat_dev"] = (values["vbat"] - values["m_1402"]) / values["m_1402"] * 100.0
    try:
        m_201 = values.prev("E3", "v5a")                   # +5V_A with the meter, measured before the display covered TP201
    except KeyError:
        m_201 = None
    if values.get("v5a") and m_201:
        o["k5va"] = 2.0 * m_201 / values["v5a"]
    return o


E6 = Experiment(
    "E6", "Let the PC read the board",
    goal="Read the processor's clock, crystal, charger and sensor state straight from the board, and record the board's own serial number.",
    why="It proves the link between PC and board that the later experiments use, with a read that changes nothing on the board.",
    need=["ST-LINK and pogo head as in E4", "PC with this kit and Python", "multimeter"],
    stage=1, image="bringup_bench.hex", power="7.4 V, limit 0.50 A. No USB.", requires=["E5"], people="2 (one holds the pogo head)", minutes=15,
    explain="The program reads a block of the board's memory through the ST-LINK while the firmware keeps running. Nothing is written and the board is not reset. "
            "By hand, if the program cannot read the board after several tries: in STM32CubeProgrammer connect with Mode Hot plug, open Memory & File editing, "
            "enter address 0x24004804 and size 0xB0, click Read, save the data as a file named e6.bin in the kit's folder 'tools', and run:  py rfvd_lab.py --dump e6.bin E6",
    steps=[
        S("Board running as after E5. Clip the ST-LINK ground lead first, then hold the pogo head on J901 and keep it there. Close STM32CubeProgrammer if it is open."),
        S("The program reads the board twice, 10 s apart.",
          R("uid", "Board serial number (MCU ID)", kind="auto"),
          R("sysclk", "Processor clock as the firmware set it up", kind="auto", unit="MHz", lo=200.0, hi=200.0),
          R("hclk", "Bus clock as the firmware set it up", kind="auto", unit="MHz", lo=100.0, hi=100.0),
          R("dev_id", "Device ID", kind="auto", want="0x450"),
          R("rev_id", "Silicon revision", kind="auto", want="0x2003", soft=True, on_note="0x1003 is the older silicon revision: it works, report it"),
          R("reset", "Cause of the last reset", kind="auto"),
          R("hse", "12 MHz oscillator in use (1 = yes)", kind="auto", want=1),
          R("hsi", "Internal 64 MHz oscillator on (0 = off)", kind="auto", want=0, soft=True, on_note="the internal oscillator is still on; report it"),
          R("lse", "32 kHz crystal running (1 = yes)", kind="auto", want=1, soft=True, on_note="the 32 kHz crystal does not run: the board works, its clock does not keep time; report it"),
          R("rtc_step", "Board clock advance between the two reads (10 s or a little more)", kind="auto", unit="s"),
          R("mode", "Supply mode", kind="auto"),
          R("mode_n", "Supply mode number (0 or 1 = linear regulator)", kind="auto", lo=0, hi=1, on_fail="The switching regulator is reported on. This firmware must never do that."),
          R("sync_pin", "Switching-regulator clock pin (0 = off)", kind="auto", want=0, on_fail="The switching regulator's clock pin is high."),
          R("chg_rc", "Charger chip set-up result (0 = done)", kind="auto", want=0, soft=True,
            on_note="the charger chip does not answer on this board, so its readings (USB voltage, pack voltage) are not shown. Never plug a USB cable into this board. E7 can still be done; the measurement firmware of E10 does not record on such a board, so do not start E8 on it. Report it"),
          R("chg_read_rc", "Charger chip reading result (0 = done)", kind="auto", want=0, soft=True,
            on_note="the charger chip does not answer on this board, so its readings (USB voltage, pack voltage) are not shown. Never plug a USB cable into this board. E7 can still be done; the measurement firmware of E10 does not record on such a board, so do not start E8 on it. Report it"),
          R("buck_pg", "Switching-regulator 'power good' input (recorded)", kind="auto"),
          R("pg_faults", "Power-good faults counted (recorded)", kind="auto"),
          R("chg_allowed", "Charging allowed (0 = no)", kind="auto", want=0, on_fail="Charging is allowed. On a bench supply it must be forbidden: switch the supply off and on, and run E6 again."),
          R("vbus", "USB voltage seen by the charger", kind="auto", unit="V", hi=1.0, optional=True, on_fail="A USB cable is plugged in. Unplug it."),
          R("vbat", "Pack voltage read by the board", kind="auto", unit="V"),
          R("tmp_ok", "Board temperature sensor answers (1 = yes)", kind="auto", want=1, soft=True, on_note="the TMP117 does not answer; report it"),
          R("tmp", "Board temperature", kind="auto", unit="°C", lo=10, hi=60, soft=True),
          R("v5a", "+5V_A read by the board", kind="auto", unit="V"),
          auto=_e6_read),
        S("Measure TP1402 with the meter: black probe on TP505, red probe on TP1402. (TP201 lies under the display; the program takes its reading from E3.)",
          R("m_1402", "TP1402 with the meter", unit="V", lo=7.0, hi=7.6, soft=True, on_note="check that the supply is set to 7.4 V; carry on")),
        S("The program compares the board's readings with the meter.",
          R("vbat_dev", "Pack voltage: board reading against the meter", kind="auto", unit="%", lo=-1.0, hi=1.0, soft=True, optional=True, on_note="the board's pack-voltage reading is off by more than 1 %; report it"),
          R("k5va", "+5V_A monitor ratio k_5VA for this board (nominal 2.000)", kind="auto", lo=1.975, hi=2.025, soft=True, optional=True, on_note="outside 1.975 to 2.025; report it"),
          auto=_e6_compare),
    ],
    if_stop=ONE_RULE,
    constants=lambda v, s: {"board_serial_MCU_ID": v["uid"], "silicon_revision": v["rev_id"], "k_5VA": round(v["k5va"], 4) if "k5va" in v else "not measured",
                            "pack_voltage_reading_error_percent": round(v["vbat_dev"], 2) if "vbat_dev" in v else "not measured"},
    present="the table 'what the board reports about itself': clock, crystal, sensors, pack voltage against the meter.",
)


# ------------------------------------------------------------------ E7
def _speeds(text):
    """'W 9.6 R 11.4 MB/s C10' -> (9.6, 11.4)"""
    w = r = None
    t = text.split()
    for i, tok in enumerate(t):
        try:
            if tok == "W":
                w = float(t[i + 1])
            if tok == "R":
                r = float(t[i + 1])
        except (IndexError, ValueError):
            pass
    return w, r


def _e7_flash_storage(ctx, values, out):
    b = ctx.need_board()
    image, snap = ctx.retry(lambda: _which(b), "check the firmware on the board")
    if image == "measure":
        out("    The measurement firmware is on the board. E7 replaces it and ends with the bench firmware: run E10 again afterwards.")
        snap = {"g_bringup_3b": {"mode": 0, "charger_read_rc": 1, "vbus_mv": 0}}      # that firmware cannot start the switching regulator
    p = snap["g_bringup_3b"]
    if p["mode"] not in (0, 1):
        raise RuntimeError("the board reports the switching regulator on. Nothing is flashed in that state: supply output off and on, then run E7 again.")
    if image == "bench" and p["charger_read_rc"] == 0 and p["vbus_mv"] > 1000:
        raise RuntimeError("a USB cable is plugged in. Unplug it and run E7 again.")
    if image == "storage":
        out("    The storage test firmware is already on the board (an earlier run of E7 stopped). It is used as it is.")
        return {"fw_storage": "loaded and running"}
    if not ctx.asker.pause("    Head held on J901? Press Enter to load the storage test firmware (q to stop): "):
        raise ProgramStepError("stopped by the operator; nothing was loaded")
    out("    Loading the storage test firmware (about 20 s). Hold the head steady ...")
    ctx.retry(lambda: ctx.flash("storage"), "load the storage test firmware")
    ctx.sleep(3)
    ctx.retry(lambda: b.snapshot("storage"), "check that the storage test firmware runs")
    return {"fw_storage": "loaded and running"}


def _which(b):
    """('bench' or 'storage', its variables); raises BoardError if neither firmware answers."""
    image, snap = b.identify()
    if image in ("bench", "storage"):
        return image, snap
    key, text = b.read_log_any()
    if key is not None and key.startswith("measure"):
        return "measure", None
    raise rb.BoardError("no firmware of this kit answers")


def _req(ctx, n, timeout=30.0):
    b = ctx.need_board()
    return ctx.retry(lambda: b.request("storage", "g_bringup_3c", n, timeout_s=timeout), "run storage request %d" % n)["g_bringup_3c"]


def _e7_psram(ctx, values, out):
    c = _req(ctx, 1)
    rcs = [c["last_rc"]]
    o = {"ps_id": c["psram_id"][:4], "ps_init": c["psram_init_rc"]}
    c = _req(ctx, 2)
    rcs.append(c["last_rc"])
    o["ps_quick"] = c["psram_test_result"]
    o["ps_quick_text"] = c["psram_test_text"]
    passes = fails = 0
    for i in range(10):
        out("    full memory test %d of 10 ..." % (i + 1))
        c = _req(ctx, 3, timeout=60.0)
        rcs.append(c["last_rc"])
        if c["psram_full_result"] == 1:
            passes += 1
        else:
            fails += 1
    o["ps_rc"] = "none" if not any(rcs) else ", ".join(str(r) for r in rcs if r)
    o.update(ps_full_pass=passes, ps_full_fail=fails, ps_full_ms=c["psram_full_ms"], ps_full_text=c["psram_full_text"], ps_burst=c["psram_max_burst_us"])
    return o


def _e7_card(ctx, values, out):
    c = _req(ctx, 4, timeout=90.0)
    o = {"sd_cd": c["sd_cd_pin"], "sd_state": c["sd_state"], "sd_gb": round(c["sd_sectors"] * 512 / 1e9, 1), "sd_free_gb": round(c["sd_free_bytes"] / 1e9, 1),
         "sd_arg": "0x%08X" % c["acmd41_arg_sent"], "sd_ready": (c["acmd41_ocr"] >> 31) & 1, "sd_s18a": (c["acmd41_ocr"] >> 24) & 1}
    if c["sd_state"] != 2:
        return o
    out("    card speed test ...")
    c = _req(ctx, 5, timeout=180.0)
    w, r = _speeds(c["sd_test_text"])
    o.update(sd_test=c["sd_test_result"], sd_text=c["sd_test_text"], sd_speed="read" if w is not None else "missing")
    if w is not None:
        o["sd_write"] = w
    if r is not None:
        o["sd_read"] = r
    c = _req(ctx, 6)
    o["sd_end"] = c["sd_state"]
    return o


def _e7_flash_bench(ctx, values, out):
    b = ctx.need_board()
    snap = ctx.retry(lambda: b.snapshot("storage"), "check the board before the bench firmware is loaded")
    if snap["g_bringup_3b"]["mode"] not in (0, 1):
        raise RuntimeError("the board reports the switching regulator on. Nothing is flashed in that state: supply output off and on, then run 'py rfvd_lab.py flash bench'.")
    out("    Loading the bench firmware again (about 20 s). Hold the head steady ...")
    ctx.retry(lambda: ctx.flash("bench"), "load the bench firmware")
    ctx.sleep(3)
    ctx.retry(lambda: b.snapshot("bench"), "check that the bench firmware runs")
    return {"fw_bench": "loaded and running"}


def _e7_charts(run, store):
    v = run["values"]
    rows = []
    if isinstance(v.get("sd_write"), (int, float)):
        rows.append(dict(label="Card write speed", value=v["sd_write"], lo=6.8, hi=None, unit="MB/s", verdict=run["verdicts"].get("sd_write", "pass")))
    if not rows:
        return []
    return [("storage", "Card write speed against the 6.8 MB/s limit for recording",
             sp.windows(rows, title="microSD card", note="The recorder writes 3.4 MB/s; the pass limit is twice that."))]


E7 = Experiment(
    "E7", "Test the memory chip and the microSD card",
    goal="Prove the 8 MiB buffer memory and the card slot, and measure how fast this card writes.",
    why="Recording needs both. This test uses its own small firmware that touches nothing else, so a fault here points at one place.",
    need=["microSD card, 8 GB or larger, formatted with the SD Association formatter", "ST-LINK and pogo head", "PC with this kit"],
    stage=2, image="the program loads bringup_3c.hex, and bringup_bench.hex again at the end", power="7.4 V, limit 0.50 A. No USB.",
    requires=["E6"], people="2 (one holds the pogo head for about 4 minutes)", minutes=20,
    explain="The storage test firmware has no display code: THE SCREEN STAYS DARK while it is on the board. That is normal. "
            "It does not start the switching regulator or the charger by itself, and this program never asks it to; do not write to the board with any other tool while it is loaded. "
            "The program sends six test requests through the ST-LINK and reads each result. If the head loses contact, reseat it and press Enter: the program carries on.",
    steps=[
        S("Supply output off. Push the microSD card into J601 (west edge) until it clicks. Supply on, 7.4 V, limit 0.50 A. Hold the pogo head on J901.",
          R("card_model", "Card make, model and size as printed on it", kind="text")),
        S("The program checks the board, then loads the storage test firmware. The screen goes dark.",
          R("fw_storage", "Storage test firmware", kind="auto", want="loaded and running"),
          auto=_e7_flash_storage),
        S("Memory chip: identity, a quick test, then the full 8 MiB test ten times (about 3 s each).",
          R("ps_id", "Memory chip identity (0d5d = AP Memory, known good die)", kind="auto", want="0d5d", on_fail="The memory chip U602 does not answer correctly."),
          R("ps_quick", "Quick test (1 = PASS)", kind="auto", want=1),
          R("ps_full_pass", "Full tests passed, of 10", kind="auto", want=10, on_fail="The memory chip fails its full test."),
          R("ps_full_fail", "Full tests failed", kind="auto", want=0),
          R("ps_rc", "Error codes returned by the memory requests", kind="auto", want="none", on_fail="The firmware reported an error for a memory test request."),
          R("ps_full_ms", "Duration of one full test", kind="auto", unit="ms"),
          R("ps_full_text", "Result text", kind="auto"),
          auto=_e7_psram),
        S("Card: detect, start-up, mount, 1 MiB write and read test, unmount.",
          R("sd_cd", "Card-detect switch (0 = card in)", kind="auto", want=0, on_fail="The board does not see a card. Push it in until it clicks, then run E7 again."),
          R("sd_state", "Card state (2 = mounted)", kind="auto", want=2, on_fail="The card did not mount. Format it with the SD Association formatter or try another card, then run E7 again."),
          R("sd_gb", "Card size", kind="auto", unit="GB"),
          R("sd_arg", "Start-up command sent (3.3 V signalling)", kind="auto", want="0xC0100000", soft=True, on_note="unexpected start-up argument; report it"),
          R("sd_s18a", "Card accepted 1.8 V signalling (must be 0)", kind="auto", want=0, soft=True, on_note="report it"),
          R("sd_text", "Card test text", kind="auto"),
          R("sd_test", "Card test result (1 = PASS, 2 = WARN)", kind="auto", lo=1, hi=1, soft_lo=1, soft_hi=2,
            on_note="the card test ended with a warning (see its text); keep the result and report it",
            on_fail="The card failed its write and read-back test (see the test text). Try another card and run E7 again."),
          R("sd_speed", "Speed figures in the test text", kind="auto", want="read", on_fail="The card test gave no speed figures (see the test text). Try another card and run E7 again."),
          R("sd_write", "Write speed", kind="auto", unit="MB/s", lo=6.8, soft_lo=3.4, on_note="this card is too slow for recording: keep the result, use a faster card for recording",
            on_fail="This card is far too slow or faulty. Try another card and run E7 again."),
          R("sd_read", "Read speed", kind="auto", unit="MB/s"),
          R("sd_end", "Card state at the end (4 = safe to remove)", kind="auto", want=4, soft=True, on_note="do not pull the card until the supply is off"),
          auto=_e7_card),
        S("The program loads the bench firmware again. The screen lights up.",
          R("fw_bench", "Bench firmware", kind="auto", want="loaded and running"),
          auto=_e7_flash_bench),
        S("Look at the screen.",
          R("screen_back", "The main menu is back", kind="yn", want="y", on_fail="Switch the supply off and on once. If the screen stays dark, run E4 from the programming step.")),
    ],
    if_stop="supply output off, write down what the program printed, and send the report bundle. If the screen is dark because the program stopped half-way, "
            "the storage test firmware is still on the board. It does not control the charger, so keep USB unplugged as always. E7 can be run again as it is, "
            "and 'py rfvd_lab.py flash bench' puts the bench firmware back.",
    if_unfinished="If the screen is dark, the storage test firmware is still on the board: run E7 again, or put the bench firmware back with  py rfvd_lab.py flash bench",
    charts=_e7_charts,
    constants=lambda v, s: {"card": v.get("card_model", ""), "card_write_speed_MBps": v.get("sd_write", "not measured"), "psram_full_test_ms": v.get("ps_full_ms", "")},
    present="one line each: 8 MiB memory passes ten full tests; card write speed against the 6.8 MB/s limit (figure E7_storage).",
)

PART1 = [E0, E1, E2, E3, E4, E5, E6, E7]
