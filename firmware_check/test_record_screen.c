/* Drives the firmware's own ui_task() with button events and prints what the RECORD screen shows
 * against what the app holds. Build: see run.sh. */
#include <stdio.h>
#include <string.h>
#include "rfvd_types.h"
#include "ui_api.h"

extern uint32_t host_ms;
extern void host_press(btn_event_t e);
extern rfvd_carrier_t host_app_carrier(void);
extern bool host_app_scanner(void);
extern const char *app_carrier_name(rfvd_carrier_t c);
typedef struct { uint16_t x, y; char s[64]; } drawn_t;
extern drawn_t host_drawn[]; extern int host_ndrawn;

static void run_ms(uint32_t ms) { for (uint32_t t = 0; t < ms; t += 50) { host_ms += 50; ui_task(); } }

/* The carrier tile is the item at y 44..108; its first line is the carrier name. */
static const char *tile_text(uint16_t y0, uint16_t y1)
{
    static char buf[200]; buf[0] = 0;
    for (int i = 0; i < host_ndrawn; i++)
        if (host_drawn[i].s[0] && host_drawn[i].y >= y0 && host_drawn[i].y < y1) { strncat(buf, host_drawn[i].s, 60); strncat(buf, " | ", 4); }
    return buf;
}

static void show(const char *step)
{
    printf("%-44s screen=%d  app carrier: %-17s  carrier tile shows: %s\n", step, (int)ui_current(),
           app_carrier_name(host_app_carrier()), tile_text(44, 108));
    printf("%-44s           app scanner: %-17s  scanner tile shows: %s\n", "", host_app_scanner() ? "ON" : "off", tile_text(132, 192));
}

int main(void)
{
    ui_init();
    run_ms(3000);                                       /* splash, then MAIN MENU */
    host_press(BTN_EVT_RECORD_SHORT); run_ms(200);       /* MAIN: focus 0 = RECORD tile -> RECORD screen */
    show("RECORD screen opened");
    for (int k = 1; k <= 3; k++) {
        host_press(BTN_EVT_RECORD_SHORT); run_ms(200);   /* focus 0 = CARRIER: select = next carrier */
        char lab[64]; snprintf(lab, sizeof lab, "RECORD short on CARRIER (press %d), +0.2 s", k); show(lab);
        run_ms(2000);
        snprintf(lab, sizeof lab, "  ... 2 s later"); show(lab);
    }
    host_press(BTN_EVT_MARK_SHORT); run_ms(200);
    show("MARK short (focus to SCANNER), +0.2 s");
    host_press(BTN_EVT_RECORD_SHORT); run_ms(200);
    show("RECORD short on SCANNER (dialog)");
    host_press(BTN_EVT_MARK_SHORT); run_ms(100); host_press(BTN_EVT_RECORD_SHORT); run_ms(500);
    show("CONFIRM in the dialog");
    host_press(BTN_EVT_BOTH_LONG); run_ms(3000);
    show("REC+MARK 3 s (leave scanner mode)");
    return 0;
}
