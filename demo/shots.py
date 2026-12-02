"""--shot: draws every page (and every calibration panel and board screen) to PNG files, then exits."""
import os
import subprocess


def _grab(app, path):
    app.update()
    app.update_idletasks()
    x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    try:
        from PIL import ImageGrab
        ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=os.environ.get("DISPLAY")).save(path)
        return
    except Exception:
        pass
    subprocess.run(["import", "-window", "root", "-crop", "%dx%d+%d+%d" % (w, h, x, y), path], check=False)


def take_shots(app, out_dir, wait_ms=300):
    os.makedirs(out_dir, exist_ok=True)
    steps = []

    def page(i, name, before=None):
        def f():
            app.nb.select(i)
            if before:
                before()
            app.current_page().on_show()
            app.current_page().on_tick()
        steps.append((f, name))

    screen_page = app.pages[0]
    for scr in ("main", "status", "selftest", "service", "record", "past"):
        page(0, "1_screen_%s" % scr, lambda s=scr: screen_page.screen.go(s))
    def rec_seq(*events):
        def f():
            screen_page.screen.go("record")
            for e in events:
                screen_page.screen.press(e)
        return f
    page(0, "1_screen_record_carrier2", rec_seq("record", "record"))
    page(0, "1_screen_record_dialog", rec_seq("mark", "record"))
    page(0, "1_screen_record_scanner_on", rec_seq("mark", "record", "mark", "record"))
    page(0, "1_screen_record_after_scanner", lambda: screen_page.screen.press("both_hold"))
    page(1, "2_board")
    page(2, "3_storage")
    if app.simulated:
        def sim_test():
            app.link.submit("sim_flash", image="storage")
            for v in app.pages[2].vars:
                v.set(True)
        page(2, "3_storage_flashing", sim_test)
        page(2, "3_storage_ready")
        page(2, "3_storage_running", lambda: app.link.submit("storage_test"))
        steps.append((lambda: None, "_wait"))
        page(2, "3_storage_done")
    page(3, "4_input")
    page(3, "4_input_raw", lambda: (setattr(app.pages[3], "mode", "raw"), app.pages[3].redraw()))
    page(3, "4_input_back", lambda: (setattr(app.pages[3], "mode", "trace"), app.pages[3].redraw()))
    for k in range(5):
        page(4, "5_cal_panel%d" % (k + 1), lambda k=k: app.pages[4].go(k))
    page(5, "6_experiments", lambda: (app.pages[5].tree.selection_set("E7"), app.pages[5]._select()))

    def wait_for_rec():
        if app.rec is None and getattr(app, "rec_path", None):
            app.after(500, wait_for_rec)
            return
        run(0)

    def run(n):
        if n >= len(steps):
            app.destroy()
            return
        f, name = steps[n]
        if name == "_wait":
            if app.link is not None and (app.link.job_progress is not None or not app.link.jobs.empty()):
                app.after(500, lambda: run(n))
                return
            app.after(1500, lambda: run(n + 1))
            return
        f()
        app.after(wait_ms, lambda: (_grab(app, os.path.join(out_dir, name + ".png")), run(n + 1)))

    wait_for_rec()
