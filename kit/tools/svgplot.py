"""Small SVG chart writer, standard library only. Used by rfvd_lab.py for the report figures.

Two chart types: xy(...) for lines and points with optional log axes and shaded bands, and
windows(...) for "reading against its allowed window" rows. Output is one <svg> string that a
browser shows and that PowerPoint (2019 or newer) accepts through Insert > Pictures.
"""
import math

FONT = "Segoe UI, Arial, sans-serif"
COLORS = ["#004488", "#BB5566", "#DDAA33", "#228833", "#66CCEE", "#AA3377", "#555555"]
INK, GRID, MUTED = "#17202e", "#d5dae1", "#5b6675"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def fmt(v, sig=4):
    """Short number text: 4 significant digits, no trailing zeros."""
    if v is None:
        return ""
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e5 or a < 1e-3:
        s = "%.*e" % (sig - 1, v)
        m, e = s.split("e")
        return "%se%d" % (m.rstrip("0").rstrip("."), int(e))
    d = max(0, sig - 1 - int(math.floor(math.log10(a))))
    s = "%.*f" % (d, v)
    return s.rstrip("0").rstrip(".") if "." in s else s


def nice_ticks(lo, hi, n=6):
    if not (hi > lo):
        hi = lo + (abs(lo) if lo else 1.0)
    span = hi - lo
    raw = span / max(1, n)
    mag = 10 ** math.floor(math.log10(raw))
    step = min((1, 2, 2.5, 5, 10), key=lambda m: abs(m * mag - raw)) * mag
    t0 = math.ceil(lo / step - 1e-9) * step
    out = []
    t = t0
    while t <= hi + step * 1e-9:
        out.append(0.0 if abs(t) < step * 1e-9 else t)
        t += step
    return out


def log_ticks(lo, hi):
    a, b = math.floor(math.log10(lo)), math.ceil(math.log10(hi))
    major = [10.0 ** k for k in range(int(a), int(b) + 1)]
    minor = [m * 10.0 ** k for k in range(int(a), int(b) + 1) for m in (2, 5)]
    return [t for t in major if lo * 0.999 <= t <= hi * 1.001], [t for t in minor if lo <= t <= hi]


def _wrap(text, width):
    """Breaks a text into lines of at most `width` characters, at spaces."""
    lines, cur = [], ""
    for word in str(text).split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = (cur + " " + word) if cur else word
    if cur:
        lines.append(cur)
    return lines


def xy(series, title="", xlabel="", ylabel="", logx=False, logy=False, bands=(), hlines=(), width=760, height=430, note=""):
    """series: list of dict(name, x, y, style='line'|'points'|'both', color index optional).
    bands: list of (y_lo, y_hi, label) or (y_lo, y_hi, label, colour): shaded horizontal bands. hlines: list of (y, label).
    The legend is drawn below the plot, so that it never lies over a trace; a long note is broken into lines."""
    ml, mr, mt = 74, 20, 42 if title else 16
    pw = width - ml - mr
    rows, used = [], 0.0                                   # legend entries, in rows that fit the width of the plot
    for i, s in enumerate(series):
        if not s.get("name"):
            continue
        w = 40 + 6.4 * len(s["name"])
        if not rows or used + w > pw:
            rows.append([])
            used = 0.0
        rows[-1].append((i, used))
        used += w
    notes = _wrap(note, int((width - ml - 10) / 5.5)) if note else []
    mb = 48 + (16 * len(rows) + 4 if rows else 0) + (14 * len(notes) + 4 if notes else 0)
    ph = height - mt - mb
    xs = [v for s in series for v in s["x"] if v is not None and (not logx or v > 0)]
    ys = [v for s in series for v in s["y"] if v is not None and (not logy or v > 0)]
    ys += [b[0] for b in bands] + [b[1] for b in bands] + [h[0] for h in hlines]
    if logy:
        ys = [v for v in ys if v > 0]
    if not xs or not ys:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="60"><text x="10" y="30" font-family="%s" font-size="13" fill="%s">%s: no data yet</text></svg>' % (width, FONT, MUTED, esc(title))
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if logx:
        x0, x1 = x0 / 1.15, x1 * 1.15
    else:
        pad = (x1 - x0) * 0.04 or abs(x0) * 0.05 or 1.0
        x0, x1 = x0 - pad, x1 + pad
    if logy:
        y0, y1 = y0 / 1.3, y1 * 1.3
    else:
        pad = (y1 - y0) * 0.08 or abs(y0) * 0.05 or 1.0
        y0, y1 = y0 - pad, y1 + pad

    def X(v):
        f = (math.log10(v) - math.log10(x0)) / (math.log10(x1) - math.log10(x0)) if logx else (v - x0) / (x1 - x0)
        return ml + f * pw

    def Y(v):
        f = (math.log10(v) - math.log10(y0)) / (math.log10(y1) - math.log10(y0)) if logy else (v - y0) / (y1 - y0)
        return mt + ph - f * ph

    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" font-family="%s">' % (width, height, width, height, FONT),
         '<rect width="100%" height="100%" fill="white"/>']
    if title:
        o.append('<text x="%d" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (ml, INK, esc(title)))
    for band in bands:
        b0, b1, lab = band[0], band[1], band[2]
        col = band[3] if len(band) > 3 else "#228833"
        ya, yb = Y(max(min(b1, y1), y0)), Y(min(max(b0, y0), y1))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.12"/>' % (ml, ya, pw, max(0.0, yb - ya), col))
        if lab:
            o.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="%s" text-anchor="end">%s</text>' % (ml + pw - 4, ya + 12, col, esc(lab)))
    xt_major, xt_minor = (log_ticks(x0, x1) if logx else (nice_ticks(x0, x1), []))
    yt_major, yt_minor = (log_ticks(y0, y1) if logy else (nice_ticks(y0, y1), []))
    few_x = len([t for t in xt_major if x0 <= t <= x1]) < 3            # a log axis that spans less than two decades: label the 2 and 5 lines too
    few_y = len([t for t in yt_major if y0 <= t <= y1]) < 3
    for t in xt_minor:
        o.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s" stroke-width="0.5"/>' % (X(t), mt, X(t), mt + ph, GRID))
        if few_x:
            o.append('<text x="%.1f" y="%d" font-size="11.5" fill="%s" text-anchor="middle">%s</text>' % (X(t), mt + ph + 16, INK, fmt(t)))
    for t in yt_minor:
        o.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="0.5"/>' % (ml, Y(t), ml + pw, Y(t), GRID))
        if few_y:
            o.append('<text x="%d" y="%.1f" font-size="11.5" fill="%s" text-anchor="end">%s</text>' % (ml - 7, Y(t) + 4, INK, fmt(t)))
    for t in xt_major:
        if x0 <= t <= x1:
            o.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s" stroke-width="0.8"/>' % (X(t), mt, X(t), mt + ph, GRID))
            o.append('<text x="%.1f" y="%d" font-size="11.5" fill="%s" text-anchor="middle">%s</text>' % (X(t), mt + ph + 16, INK, fmt(t)))
    for t in yt_major:
        if y0 <= t <= y1:
            o.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="0.8"/>' % (ml, Y(t), ml + pw, Y(t), GRID))
            o.append('<text x="%d" y="%.1f" font-size="11.5" fill="%s" text-anchor="end">%s</text>' % (ml - 7, Y(t) + 4, INK, fmt(t)))
    o.append('<rect x="%d" y="%d" width="%d" height="%d" fill="none" stroke="%s" stroke-width="1"/>' % (ml, mt, pw, ph, INK))
    for (hv, lab) in hlines:
        if y0 <= hv <= y1:
            o.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#BB5566" stroke-width="1.2" stroke-dasharray="6 4"/>' % (ml, Y(hv), ml + pw, Y(hv)))
            o.append('<text x="%d" y="%.1f" font-size="10.5" fill="#BB5566" text-anchor="end" paint-order="stroke" stroke="white" stroke-width="3">%s</text>' % (ml + pw - 6, Y(hv) - 4, esc(lab)))
    leg = {}
    for i, s in enumerate(series):
        col = COLORS[s.get("color", i) % len(COLORS)]
        pts = [(X(a), Y(b)) for a, b in zip(s["x"], s["y"]) if a is not None and b is not None and (not logx or a > 0) and (not logy or b > 0)]
        style = s.get("style", "both")
        if style in ("line", "both") and len(pts) > 1:
            dash = ' stroke-dasharray="7 4"' if s.get("dash") else ""
            o.append('<polyline fill="none" stroke="%s" stroke-width="1.8"%s points="%s"/>' % (col, dash, " ".join("%.1f,%.1f" % p for p in pts)))
        if style in ("points", "both"):
            for p in pts[:2000]:
                o.append('<circle cx="%.1f" cy="%.1f" r="3.2" fill="%s"/>' % (p[0], p[1], col))
        leg[i] = (s.get("name", ""), col, style, s.get("dash"))
    o.append('<text x="%.1f" y="%d" font-size="12.5" fill="%s" text-anchor="middle">%s</text>' % (ml + pw / 2, mt + ph + 36, INK, esc(xlabel)))
    o.append('<text transform="translate(16 %.1f) rotate(-90)" font-size="12.5" fill="%s" text-anchor="middle">%s</text>' % (mt + ph / 2, INK, esc(ylabel)))
    y = mt + ph + 36 + 8
    for row in rows:
        y += 16
        for i, off in row:
            name, col, style, dash = leg[i]
            lx = ml + off
            if style in ("line", "both"):
                o.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s" stroke-width="2"%s/>' % (lx, y - 4, lx + 22, y - 4, col, ' stroke-dasharray="7 4"' if dash else ""))
            if style in ("points", "both"):
                o.append('<circle cx="%.1f" cy="%d" r="3.2" fill="%s"/>' % (lx + 11, y - 4, col))
            o.append('<text x="%.1f" y="%d" font-size="11.5" fill="%s">%s</text>' % (lx + 28, y, INK, esc(name)))
    if rows:
        y += 4
    for ln in notes:
        y += 14
        o.append('<text x="%d" y="%d" font-size="10.5" fill="%s">%s</text>' % (ml, y, MUTED, esc(ln)))
    o.append("</svg>")
    return "\n".join(o)


def windows(rows, title="", width=760, note=""):
    """rows: list of dict(label, value, lo, hi, unit, verdict). Each row is drawn on its own scale:
    the allowed window is a green band in the middle third, the reading a marker."""
    rh, ml, mr, mt = 30, 230, 150, 42 if title else 14
    height = mt + rh * len(rows) + (34 if note else 16)
    pw = width - ml - mr
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" font-family="%s">' % (width, height, width, height, FONT),
         '<rect width="100%" height="100%" fill="white"/>']
    if title:
        o.append('<text x="12" y="24" font-size="15" font-weight="600" fill="%s">%s</text>' % (INK, esc(title)))
    for i, r in enumerate(rows):
        y = mt + i * rh
        lo, hi, v = r.get("lo"), r.get("hi"), r.get("value")
        o.append('<text x="%d" y="%d" font-size="12" fill="%s" text-anchor="end">%s</text>' % (ml - 10, y + 19, INK, esc(r["label"])))
        o.append('<rect x="%d" y="%d" width="%d" height="%d" fill="#f1f3f6"/>' % (ml, y + 7, pw, rh - 14))
        if lo is not None and hi is not None and hi > lo:
            span = hi - lo
            a, b = lo - span, hi + span                      # window occupies the middle third
        elif lo is not None:
            a, b = lo - abs(lo) * 0.5 - 1e-9, lo + abs(lo) * 1.5 + 1e-9
        elif hi is not None:
            a, b = hi - abs(hi) * 1.5 - 1e-9, hi + abs(hi) * 0.5 + 1e-9
        else:
            a, b = 0.0, 1.0

        def P(q):
            return ml + max(0.0, min(1.0, (q - a) / (b - a))) * pw

        wa, wb = P(lo if lo is not None else a), P(hi if hi is not None else b)
        o.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" fill="#228833" fill-opacity="0.28"/>' % (wa, y + 7, max(1.0, wb - wa), rh - 14))
        if v is not None:
            ok = r.get("verdict", "pass") == "pass"
            col = "#004488" if ok else "#BB5566"
            o.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s" stroke-width="3"/>' % (P(v), y + 3, P(v), y + rh - 3, col))
            o.append('<text x="%d" y="%d" font-size="12" fill="%s" font-weight="600">%s %s</text>' % (ml + pw + 10, y + 19, col, fmt(v, 5), esc(r.get("unit", ""))))
        if lo is not None:
            o.append('<text x="%.1f" y="%d" font-size="9.5" fill="%s" text-anchor="middle">%s</text>' % (wa, y + rh + 1, MUTED, fmt(lo, 5)))
        if hi is not None:
            o.append('<text x="%.1f" y="%d" font-size="9.5" fill="%s" text-anchor="middle">%s</text>' % (wb, y + rh + 1, MUTED, fmt(hi, 5)))
    if note:
        o.append('<text x="12" y="%d" font-size="10.5" fill="%s">%s</text>' % (height - 8, MUTED, esc(note)))
    o.append("</svg>")
    return "\n".join(o)


if __name__ == "__main__":
    import sys
    lv = [0.1, 0.2, 0.5, 1, 2, 5, 10, 18]
    s = xy([dict(name="measured", x=lv, y=[0.0889 * v - 0.004 for v in lv], style="points"),
            dict(name="fit", x=lv, y=[0.0889 * v - 0.0045 for v in lv], style="line", color=1)],
           title="Demo: detector output against input level", xlabel="V peak at J702A", ylabel="VENV - EREF (V)", logx=True, logy=True, note="demo data")
    w = windows([dict(label="+3V3_D (J901 pad 1)", value=3.301, lo=3.267, hi=3.333, unit="V"),
                 dict(label="+5V_A (TP201)", value=5.19, lo=4.839, hi=5.143, unit="V", verdict="stop"),
                 dict(label="BUCK_SYNC (TP1302)", value=0.003, lo=None, hi=0.2, unit="V")], title="Demo: rails")
    open(sys.argv[1] if len(sys.argv) > 1 else "demo.html", "w", encoding="utf-8").write("<html><body>%s<br>%s</body></html>" % (s, w))
