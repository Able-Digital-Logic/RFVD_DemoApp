# Firmware check: RECORD screen, carrier and scanner mode

Date: 2026-12-02. Source checked: `firmwareDraft2/src/ui/ui.c` and `ui_logic.c` (the same RECORD-screen code is in `RFVD_Rev6_Firmware`). The repository README gives `firmwareDraft2` as the source of the bring-up builds. This check did not compare the source with the kit's `.hex` files.

## 1. Result

| Function | Menu logic (`ui_logic.c`) | Screen drawing (`ui.c`) |
|---|---|---|
| Carrier (RECORD short on CARRIER, or tap) | Correct. It sends the next carrier to the app. | **Fault.** The tile shows the carrier from one press before. |
| Scanner mode (SCANNER MODE, then CONFIRM) | Correct. Dialog, then display off, then scanner mode on. | Correct. The `[X]` is not visible, because CONFIRM turns the display off. This is the design. |
| Leave scanner mode (RECORD + MARK, 3 s) | Correct. Scanner mode off, the display wakes on RECORD. | Correct. |

## 2. Cause of the carrier fault

`ui_task()` reads the app status into `s_app` (`snapshot()`) before it handles the buttons. `exec()` then calls `app_set_carrier()`, which changes the app at once. The redraw reads `s_app`, which still holds the old carrier. The periodic refresh (every 500 ms) redraws only the dynamic fields, not the tiles. Thus the tile stays one press behind until a different event redraws it (for example a MARK press that moves the focus).

## 3. Correction

`ui_c_record_redraw.patch` adds one block to `exec()`: after the carrier or scanner action, read the app status again before the redraw. The test with the patched `ui.c` shows the new carrier at once (`result_patched.txt`).

The team must approve the correction and build the firmware. Do not load a firmware build that is not in the kit (kit rule 5).

## 4. How the check was done

The firmware's own `ui.c` and `ui_logic.c` were compiled on a PC with `stubs.c` (stand-ins for the hardware and for the app, copied from `app.c`). `test_record_screen.c` presses the buttons through `ui_task()` and prints what the screen draws against what the app holds.

```
gcc -std=c11 -Istub -I<firmwareDraft2>/include -I<firmwareDraft2>/src/ui -I<firmwareDraft2>/src/ui/fonts \
    -DRFVD_UI_ON_LDO -DRFVD_BRINGUP_UI <firmwareDraft2>/src/ui/ui.c <firmwareDraft2>/src/ui/ui_logic.c \
    stubs.c test_record_screen.c -lm -o test_record_screen
```

## 5. The app's emulated screen

`demo/ui_logic.py` is a port of the firmware's menu state machine. `test_logic_seq.c` (firmware) and `py_seq.py` (app) run the same 38 inputs from `seq.txt`. The results (`result_logic_firmware.txt`, `result_logic_app.txt`) are the same at 37 steps. Step 27 is different on purpose: START on the board turns the display off and starts a recording; the PC copy only shows a message.
