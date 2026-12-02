"""Finds the bring-up kit and imports its modules.

The app does not copy the kit's code. It imports the kit's own reader, board access, analysis and
calibration modules from <kit>/tools, so the checks of the kit stay in one place.
"""
import importlib
import json
import os
import sys

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(APP_DIR)                       # the folder that holds the app folder


def find_kit(explicit=None):
    """The kit folder holds tools/rfvd_board.py. Returns its absolute path or None."""
    cands = [explicit, os.environ.get("RFVD_KIT"),
             os.path.join(APP_DIR, "kit"),                      # the copy bundled with the app (GitHub repository)
             os.path.join(ROOT_DIR, "BringupSteps"),
             os.path.join(ROOT_DIR, "BringupSteps", "BringupSteps"),
             os.path.join(APP_DIR, "BringupSteps")]
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "tools", "rfvd_board.py")):
            return os.path.abspath(c)
    return None


def default_recording_dir():
    """The first folder that holds SEGnnnn.RFV files: the app's own 'recordings' folder, then RawData and
    RFVData beside the app."""
    for d in (os.path.join(APP_DIR, "recordings"), os.path.join(ROOT_DIR, "RawData"), os.path.join(ROOT_DIR, "RFVData")):
        if os.path.isdir(d):
            if any(f.upper().endswith(".RFV") for f in os.listdir(d)):
                return d
            for sub, dirs, files in os.walk(d, followlinks=True):
                dirs.sort()
                if any(f.upper().endswith(".RFV") for f in files):
                    return sub
    return None


class Kit:
    """The kit's modules, imported from <kit>/tools."""

    def __init__(self, path):
        self.path = path
        self.tools = os.path.join(path, "tools")
        self.fw_dir = os.path.join(path, "firmware")
        self.experiments_dir = os.path.join(path, "experiments")
        self.results_dir = os.path.join(path, "results")
        if self.tools not in sys.path:
            sys.path.insert(0, self.tools)
        self.rb = importlib.import_module("rfvd_board")
        self.rs = importlib.import_module("rfvd_session")
        self.ra = importlib.import_module("rfvd_analysis")
        self.rc = importlib.import_module("rfvd_cal")
        self.rr = importlib.import_module("rfvd_read")
        self.manifest = self.rb.load_manifest(self.fw_dir)

    def card_pdf(self, exp_id):
        """Path of the printed card of an experiment (E00_... .pdf), or None."""
        if not os.path.isdir(self.experiments_dir):
            return None
        pre = "E%02d_" % int(exp_id[1:]) if exp_id.startswith("E") else exp_id
        for f in sorted(os.listdir(self.experiments_dir)):
            if f.startswith(pre) and f.lower().endswith(".pdf"):
                return os.path.join(self.experiments_dir, f)
        return None

    def calibration_files(self):
        """results/board_N/calibration.json files that the kit wrote, newest first."""
        out = []
        if os.path.isdir(self.results_dir):
            for d in sorted(os.listdir(self.results_dir)):
                p = os.path.join(self.results_dir, d, "calibration.json")
                if os.path.isfile(p):
                    out.append(p)
        out.sort(key=os.path.getmtime, reverse=True)
        return out

    @staticmethod
    def load_json(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
