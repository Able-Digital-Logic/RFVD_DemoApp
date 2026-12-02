"""RFVD Rev A demonstration app.

  python rfvd_demo.py                     the first recording in recordings\\ (or ..\\RawData), no live link
  python rfvd_demo.py --sim               rehearsal with the kit's simulated board (marked SIMULATED)
  python rfvd_demo.py --live              live board through the ST-LINK on J901
  python rfvd_demo.py --rec <folder>      another recording (a folder with SEG0000.RFV ...)
  python rfvd_demo.py --kit <folder>      another copy of the bring-up kit (default: kit\\ in this folder)
  python rfvd_demo.py --shot <dir>        draw every page once to PNG files and exit (for checking)

Needs Python 3.8 or newer with numpy and matplotlib (Anaconda has both) and tkinter.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main(argv=None):
    ap = argparse.ArgumentParser(description="RFVD Rev A demonstration app")
    ap.add_argument("--rec", help="folder of one recording")
    ap.add_argument("--kit", help="folder of the bring-up kit (holds tools/rfvd_board.py)")
    ap.add_argument("--cli", help="path of STM32_Programmer_CLI")
    ap.add_argument("--sim", action="store_true", help="simulated board (rehearsal)")
    ap.add_argument("--live", action="store_true", help="live board through the ST-LINK")
    ap.add_argument("--shot", help="draw every page to PNG files in this folder, then exit")
    a = ap.parse_args(argv)

    from demo.kit import Kit, default_recording_dir, find_kit
    kit_dir = find_kit(a.kit)
    if kit_dir is None:
        msg = ("The bring-up kit was not found. It belongs in the folder 'kit' beside rfvd_demo.py "
               "(kit\\tools\\rfvd_board.py). Download the full repository again, or start the app with --kit <folder>.")
        try:
            import tkinter.messagebox as mb
            import tkinter as tk
            r = tk.Tk()
            r.withdraw()
            mb.showerror("RFVD demo", msg)
        except Exception:
            print(msg)
        return 2
    kit = Kit(kit_dir)
    rec = a.rec or default_recording_dir()
    mode = "sim" if a.sim else ("stlink" if a.live else "recording")
    from demo.app import App
    app = App(kit, rec_path=rec, mode=mode, cli=a.cli)
    if a.shot:
        from demo.shots import take_shots
        app.after(500, lambda: take_shots(app, a.shot))
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
