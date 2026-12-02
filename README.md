# RFVD demo app

This app shows the RFVD Rev A board (RF-induced voltage detector for implant leads in MRI) on a PC. The board has no display. The app replaces the display and shows the data of the board and of its recordings.

This folder holds everything that the app needs: the app, the bring-up kit that it uses, and the check of the board's RECORD screen. The recordings are not in the repository, because they are too large (see section 2).

## 1. Requirements

- Windows (the launchers are `.bat` files). The app itself also runs on macOS and Linux with `python rfvd_demo.py`.
- Python 3.8 or newer with numpy, matplotlib and tkinter. Anaconda has all three.
- For the live board only: STM32CubeProgrammer and the ST-LINK V3 MINIE with the programming head for J901.

## 2. How to start

1. Download or clone this repository. Keep the folder structure.
2. Put a recording in the folder `recordings`. A recording is the folder that holds `SEG0000.RFV`, `SEG0001.RFV` and so on. Copy it from the microSD card (`RFVD\REC\<recording>`) or from the team's drive.
3. Double-click `RFVD_Demo.bat`. The app opens the first recording that it finds in `recordings`.
4. The first time, the app reads the full recording. This takes 10 to 60 s. The app then keeps a summary in the folder `cache` (less than 1 MB), so the next start is fast.

Without a recording, the app starts with empty pages. Use "Open recording..." (bottom right) to open one from another folder.

From a terminal:

```
pip install -r requirements.txt
python rfvd_demo.py                  recording only
python rfvd_demo.py --live           live board through the ST-LINK
python rfvd_demo.py --sim            the kit's simulated board (marked SIMULATED)
python rfvd_demo.py --rec <folder>   another recording
```

| Launcher | What it does |
|---|---|
| `RFVD_Demo.bat` | Recording only. No connection to the board. |
| `RFVD_Demo_Live.bat` | Live board through the ST-LINK on J901. |
| `RFVD_Demo_Rehearsal.bat` | The simulated board of the kit. Every page then shows SIMULATED. |

You can also change the source at the top of the window.

## 3. Folder layout

| Folder or file | Contents |
|---|---|
| `rfvd_demo.py` | Start file |
| `demo\` | The app: pages, emulated screen, recording reader, live link, calibration display |
| `kit\` | The bring-up kit, issue 2026-11-22, program version 1.5 (cards, firmware files, the program `rfvd_lab`). The app imports the kit's reader, board access, analysis and calibration code from `kit\tools`. Do not change these files: `kit\SHA256SUMS.txt` holds their checksums. |
| `firmware_check\` | The check of the board's RECORD screen (carrier and scanner mode), with a correction for the firmware |
| `recordings\` | Put recordings here. Their files are not uploaded (`.gitignore`). |
| `cache\`, `data\` | Made by the app when it runs. `data` holds the levels that you type on the Calibration page. |

## 4. Pages

| Page | What it shows | Source |
|---|---|---|
| Screen | A PC copy of the board screens. Its menus follow the firmware's own state machine. | Live board or recording |
| Board and temperature | What the board reports about itself (E6), and the temperatures. | Live board or recording |
| Memory and SD test | The E7 test: ten full tests of the 8 MiB memory, and the speed of the microSD card. | Live board only |
| Input | The detector signal of a recording, the checks of the recording, and the noise. | Recording |
| Calibration | The calibration process in five panels (E12 to E14). | Recording and the levels that you type |
| Experiments | The purpose of each experiment, and its card (PDF). | The kit |

## 5. Rules

- All communication with the board is through the ST-LINK on J901.
- Do not connect a USB cable to the board.
- The app reads the board. The only writes are the six test requests of E7. The kit's code checks which firmware runs before each write.
- The app never loads firmware onto a real board. Use the kit's program (`py rfvd_lab.py flash ...` in `kit\tools`). The buttons on the Memory and SD test page open it in a terminal.
- Close the live link before you use the kit's program. The ST-LINK serves one program at a time.
- Data from the simulated board is marked SIMULATED. Do not show it as a measurement.
- Read `kit\START_HERE.pdf` before work on a real board.

## 6. The calibration page needs the levels

A recording does not store the generator frequency, the levels or the meter readings. Click "Levels of this recording" and type them from the experiment card. The app keeps them in `data\levels_<recording>.json`. Without them, panels 3 to 5 show only the steps that the app found.

The app pairs the highest step with the highest level, then the next, and so on down. A low level that makes no visible step is listed as "not resolved".

## 7. The emulated screen

The carrier and scanner mode change at once on the emulated screen. They change only this PC copy: the emulated screen does not send presses or touches to the board. The RECORD and MARK buttons on the board are the only inputs. When the measurement firmware runs, the app reads its log and shows RECORDING, RUN ENDED or SCANNER MODE.

Keys on the Screen page: M = MARK, R = RECORD, Esc = hold MARK (back), L = hold RECORD, S = hold RECORD and MARK.

The board's firmware shows the new carrier one press late. `firmware_check\README.md` gives the cause, a correction and the test.

## 8. Checking the app

`python rfvd_demo.py --shot <folder>` draws every page to PNG files and then stops. Use it to check the pages after a change.
