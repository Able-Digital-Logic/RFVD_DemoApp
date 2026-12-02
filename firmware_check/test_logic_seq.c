/* Runs a button/tap sequence through the firmware's uil_step(), applying the actions the way ui.c does
 * (SET_CARRIER, SCANNER_ON/OFF change the app), and prints the state after each input. */
#include <stdio.h>
#include <string.h>
#include "ui_logic.h"
static const char *scr[] = {"splash","main","record","past","cal","status","selftest","service"};
static const char *msg[] = {"","no_sd","busy","low_batt","start_failed","hold_to_start","run_ended"};
int main(int argc, char **argv)
{
    FILE *f = fopen(argv[1], "r");
    uil_state_t s; uil_ctx_t c; uil_out_t o; uil_input_t in;
    memset(&c, 0, sizeof c);
    c.screen_allowed = true; c.sd_ready = true; c.past_count = 1;
    uint32_t t = 1000;
    uil_init(&s, t, true);
    #define STEP(...) do { in = (uil_input_t){ __VA_ARGS__ }; c.now_ms = t; uil_step(&s, &c, &in, &o); \
        if (o.act & UIL_ACT_SET_CARRIER) c.carrier = o.carrier; \
        if (o.act & UIL_ACT_SCANNER_ON) { c.scanner_mode = true; c.screen_allowed = false; } \
        if (o.act & UIL_ACT_SCANNER_OFF) { c.scanner_mode = false; c.screen_allowed = true; } } while (0)
    STEP(.type = UIL_IN_TICK);            /* cold boot: the display wakes on the splash */
    char kind[4], a[32]; int x, y, n = 0;
    while (fscanf(f, "%3s", kind) == 1) {
        t += 200;
        if (kind[0] == 'B') {
            fscanf(f, "%31s", a);
            btn_event_t e = !strcmp(a, "record") ? BTN_EVT_RECORD_SHORT : !strcmp(a, "record_long") ? BTN_EVT_RECORD_LONG :
                            !strcmp(a, "mark") ? BTN_EVT_MARK_SHORT : !strcmp(a, "mark_hold") ? BTN_EVT_MARK_LONG : BTN_EVT_BOTH_LONG;
            STEP(.type = UIL_IN_BUTTON, .btn = e);
            snprintf(a + strlen(a), 8, "");
        } else {
            fscanf(f, "%d %d", &x, &y);
            STEP(.type = UIL_IN_TOUCH_DOWN, .x = (uint16_t)x, .y = (uint16_t)y);
            STEP(.type = UIL_IN_TOUCH_UP);
            snprintf(a, sizeof a, "tap %d,%d", x, y);
        }
        t += 200; STEP(.type = UIL_IN_TICK);   /* a pending wake happens on the next tick */
        printf("%2d %-14s screen=%-8s focus=%d dialog=%d display=%d carrier=%d scanner=%d msg=%s\n", ++n, a, scr[s.screen],
               s.focus, s.dialog != UIL_DLG_NONE, s.display_on, (int)c.carrier, c.scanner_mode, msg[s.msg]);
    }
    return 0;
}
