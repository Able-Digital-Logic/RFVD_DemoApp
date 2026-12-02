"""Report for the team and the presentation: one HTML page per board with every reading, its
window and its result, the figures, and the values worked out for the board. Standard library only.
Every figure is also written as its own SVG file, and every reading into readings.csv."""
import csv
import datetime
import os
import zipfile

from rfvd_core import INFO, NOTE, PASS, STOP, TOOL_VERSION, now, num

REPORT_CSS = """
body{font-family:Segoe UI,Arial,sans-serif;color:#17202e;max-width:900px;margin:24px auto;padding:0 16px;line-height:1.4}
h1{font-size:22px;color:#002060;border-bottom:2px solid #002060;padding-bottom:4px}
h2{font-size:16px;color:#002060;background:#e3edf7;padding:4px 8px;margin-top:28px}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}
th{text-align:left;background:#eef2f7;border-top:1px solid #17202e;border-bottom:1px solid #17202e;padding:3px 6px}
td{border-bottom:1px solid #c9cfd8;padding:3px 6px;vertical-align:top}
.pass{color:#1a6b2a;font-weight:600}.note{color:#9a6b00;font-weight:600}.stop{color:#b3263c;font-weight:600}.todo{color:#5b6675}
.banner{background:#fbeef0;border:1px solid #BB5566;padding:6px 10px;margin:10px 0;font-weight:600}
.small{font-size:12px;color:#5b6675}
figure{margin:12px 0}figcaption{font-size:12px;color:#5b6675}
@media print{h2{break-after:avoid}figure,table{break-inside:avoid}}
"""
SIM_MARK = ("<text x='50%' y='50%' text-anchor='middle' font-size='34' fill='#BB5566' fill-opacity='0.35' "
            "transform='rotate(-18 380 215)'>SIMULATED</text></svg>")


def _cls(v):
    return {PASS: "pass", NOTE: "note", STOP: "stop"}.get(v, "todo")


def _word(v):
    return {PASS: "PASS", NOTE: "PASS, with a note", STOP: "STOP", "incomplete": "not finished", None: "not done"}.get(v, str(v))


def _like(v, rd):
    """A value with as many decimals as its window is given with (3.000 V against 2.997 to 3.003 V, not '3 V')."""
    dec = 0
    for lim in (rd.lo, rd.hi):
        if isinstance(lim, float) and not callable(lim):
            s = ("%.6f" % lim).rstrip("0")
            dec = max(dec, len(s) - s.index(".") - 1)
    if dec and abs(v) < 1e5 and v != float("inf"):
        s = num(v)                                         # never fewer decimals than the value was typed with: 7.38 V stays 7.38 V
        return "%.*f" % (max(dec, len(s) - s.index(".") - 1 if "." in s else 0), v)
    return num(v)


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_report(store, experiments, out_dir=None, extra_sections=()):
    """Writes report.html, figures/*.svg and readings.csv into the board's folder. Returns the html path."""
    out_dir = out_dir or store.dir
    fig_dir = os.path.join(out_dir, "figures")
    os.makedirs(fig_dir, exist_ok=True)
    sim = bool(store.data.get("simulated"))
    h = ["<!doctype html><html><head><meta charset='utf-8'><title>RFVD board %s record</title><style>%s</style></head><body>" % (esc(store.board), REPORT_CSS)]
    h.append("<h1>RFVD SENSOR-D Rev A &middot; board %s &middot; bring-up and calibration record</h1>" % esc(store.board))
    if sim:
        h.append("<div class='banner'>SIMULATED DATA. This record was made with the program's simulated board for rehearsal. "
                 "No figure or number in it is a measurement.</div>")
    h.append("<p class='small'>Board ID (MCU): %s &nbsp;&middot;&nbsp; record started %s &nbsp;&middot;&nbsp; report written %s &nbsp;&middot;&nbsp; program version %s</p>"
             % (esc(store.data.get("uid") or "not read yet"), esc(store.data.get("created", "")), now(), TOOL_VERSION))
    h.append("<h2>Summary</h2><table><tr><th>Experiment</th><th>Result</th><th>Date</th></tr>")
    for e in experiments:
        r = store.latest(e.id)
        v = None if r is None else r["verdict"]
        h.append("<tr><td>%s &nbsp;%s</td><td class='%s'>%s</td><td>%s</td></tr>" % (e.id, esc(e.title), _cls(v), _word(v), "" if r is None else r["started"]))
    h.append("</table>")
    h.append("<h2>Every run, in order</h2><table><tr><th>Started</th><th>Experiment</th><th>Result</th><th>Cause given for a repeat after a stop</th></tr>")
    for r in store.data["runs"]:
        h.append("<tr><td>%s</td><td>%s</td><td class='%s'>%s</td><td>%s</td></tr>" % (r["started"], r["exp"], _cls(r.get("verdict")), _word(r.get("verdict")), esc(r.get("repeat_reason", ""))))
    h.append("</table>")
    rows = [["board", "experiment", "reading", "label", "value", "unit", "window", "result", "note", "time", "data"]]
    kind = "SIMULATED" if sim else "measured"
    consts = []
    for e in experiments:
        r = store.latest(e.id)
        if r is None:
            continue
        h.append("<h2>%s%s &middot; %s &nbsp;<span class='%s'>%s</span></h2>" % ("SIMULATED &middot; " if sim else "", e.id, esc(e.title), _cls(r["verdict"]), _word(r["verdict"])))
        h.append("<p class='small'>%s &nbsp;&middot;&nbsp; %s</p>" % (esc(e.goal), r["started"]))
        h.append("<table><tr><th>Reading</th><th>Value</th><th>Window</th><th>Result</th></tr>")
        vals = r["values"]
        for rd in e.readings():
            if rd.key not in vals:
                continue
            v = vals[rd.key]
            vd = r["verdicts"].get(rd.key, INFO)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                shown = _like(float(v), rd) + ((" " + rd.unit) if rd.unit else "")
            elif rd.kind == "yn":
                shown = {"y": "yes", "n": "no"}.get(v, str(v))
            else:
                shown = str(v)
            try:
                win = rd.describe(vals)
            except Exception:
                win = rd.describe()
            msg = r["messages"].get(rd.key, "")
            tail = (" &ndash; " + esc(msg)) if msg and vd != PASS else ""
            h.append("<tr><td>%s</td><td>%s</td><td>%s</td><td class='%s'>%s%s</td></tr>"
                     % (esc(rd.label), esc(shown), esc(win), _cls(vd), {PASS: "PASS", NOTE: "note", STOP: "STOP", INFO: ""}.get(vd, vd), tail))
            rows.append([store.board, e.id, rd.key, rd.label, v if isinstance(v, (int, float)) else shown, rd.unit, win, vd, msg, r["started"], kind])
        h.append("</table>")
        if e.charts:
            try:
                figs = e.charts(r, store) or []
            except Exception as ex:                                   # a chart must never block the report
                figs = []
                store.log("%s charts failed: %r" % (e.id, ex))
            for name, caption, svg in figs:
                stamp = "<text x='99%%' y='14' text-anchor='end' font-size='11' fill='#5b6675'>board %s, %s</text></svg>" % (esc(store.board), r["started"][:10])
                svg = svg.replace("</svg>", stamp)
                if sim:
                    svg = svg.replace("</svg>", SIM_MARK)
                fn = "%s_%s.svg" % (e.id, name)
                with open(os.path.join(fig_dir, fn), "w", encoding="utf-8") as f:
                    f.write(svg)
                h.append("<figure>%s<figcaption>%s &nbsp;(file: figures/%s)</figcaption></figure>" % (svg, esc(caption), fn))
        if getattr(e, "tables", None):
            try:
                tabs = e.tables(r, store) or []
            except Exception as ex:                                   # a table must never block the report
                tabs = []
                store.log("%s tables failed: %r" % (e.id, ex))
            for title, head, trows in tabs:
                h.append("<p class='small'><b>%s</b></p><table><tr>%s</tr>" % (esc(title), "".join("<th>%s</th>" % esc(c) for c in head)))
                for tr in trows:
                    h.append("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(num(c) if isinstance(c, float) else c) for c in tr))
                h.append("</table>")
                rows.append([])
                rows.append([store.board, e.id, "table (%s)" % kind, title] + list(head))
                rows.extend([store.board, e.id, "table (%s)" % kind, ""] + list(tr) for tr in trows)
        for k, v in (r.get("constants") or {}).items():
            consts.append((e.id, k, v))
    for title, body in extra_sections:
        h.append("<h2>%s</h2>%s" % (esc(title), body))
    if consts:
        h.append("<h2>Values worked out for this board</h2><table><tr><th>From</th><th>Name</th><th>Value</th></tr>")
        for eid, k, v in consts:
            h.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (eid, esc(k), esc(num(v) if isinstance(v, float) else v)))
        h.append("</table>")
    h.append("<p class='small'>Every figure is also saved as its own file in the folder <b>figures</b> (SVG: in PowerPoint use Insert, Pictures). "
             "All readings are in <b>readings.csv</b>.</p></body></html>")
    path = os.path.join(out_dir, "report.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(h))
    with open(os.path.join(out_dir, "readings.csv"), "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows(rows)
    return path


def make_bundle(store, extra_paths=()):
    """One zip with everything needed to help from a distance: results, log, report, figures."""
    name = os.path.join(store.root, "RFVD_board_%s_%s.zip" % (store.board, datetime.datetime.now().strftime("%Y%m%d_%H%M")))
    with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED) as z:
        for d, _, fs in os.walk(store.dir):
            for f in fs:
                p = os.path.join(d, f)
                if os.path.getsize(p) < 20 * 1024 * 1024:
                    z.write(p, os.path.relpath(p, store.root))
        for p in extra_paths:
            if os.path.exists(p):
                z.write(p, os.path.join("extra", os.path.basename(p)))
    return name
