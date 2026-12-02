"""Colours and chart defaults. Series colours are the first three slots of a validated categorical palette
(blue, orange, aqua: they stay apart for colour-blind readers); status colours always come with a word."""
import matplotlib

SURFACE, PAGE = "#ffffff", "#f6f6f6"
INK, INK2 = "#191919", "#666666"
GRID, AXIS = "#e7e7e7", "#c2c2c2"
S1, S2, S3 = "#257de0", "#f47230", "#00b894"        # series 1-3: 63.87 MHz / 127.73 MHz / third
GOOD, WARN, BAD = "#0aac23", "#fbb315", "#dc3c3d"
SIM = "#f47230"
MODEL = "#8a8a8a"

CARRIER_COLOUR = {"64": S1, "128": S2}
UI_FONT = ("Segoe UI", 10)
UI_BOLD = ("Segoe UI", 10, "bold")
UI_BIG = ("Segoe UI", 16, "bold")
UI_HUGE = ("Segoe UI", 28, "bold")
UI_SMALL = ("Segoe UI", 9)


def setup_matplotlib():
    import logging
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    matplotlib.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "axes.titlecolor": INK, "axes.titleweight": "bold",
        "axes.titlesize": 11, "axes.titlelocation": "left", "axes.labelsize": 9,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
        "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
        "lines.linewidth": 1.6, "lines.markersize": 7,
        "legend.frameon": False, "legend.fontsize": 8.5, "font.size": 9,
        "font.family": ["Segoe UI", "DejaVu Sans", "sans-serif"],
    })
