/* Host stand-ins for the hardware and the app, so that the firmware's own ui.c and ui_logic.c run on a PC.
 * The app functions copy firmwareDraft2/src/app.c (set_carrier, set_scanner_mode, get_status, carrier names).
 * gfx_text records every string drawn with its position, which is what the test inspects. */
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "rfvd_types.h"
#include "app.h"
#include "ui_api.h"
#include "disp_ext.h"
#include "platform.h"
#include "power_api.h"
#include "storage_api.h"
#include "signal_api.h"
#include "cal_api.h"
#include "stm32h7xx_hal.h"
#include "ui_priv.h"

RCC_TypeDef host_rcc;

/* ---- time */
uint32_t host_ms = 0;
uint32_t platform_millis(void) { return host_ms; }
uint64_t platform_micros(void) { return (uint64_t)host_ms * 1000u; }
platform_reset_t platform_reset_cause(void) { return RESET_POWER_ON; }
uint32_t platform_dev_rev(void) { return 0x20030450u; }
void platform_uid(uint32_t uid[3]) { uid[0] = 1; uid[1] = 2; uid[2] = 3; }
uint32_t sched_max_runtime_us(const char *n) { (void)n; return 0; }

/* ---- app: as firmwareDraft2/src/app.c */
static const char *const s_names[CARRIER_COUNT] = { "1.5 T 63.87 MHz", "MITS 64.00 MHz", "3 T 127.73 MHz", "MITS 128.00 MHz", "2.89 T 123.2 MHz" };
static app_status_t s_app_real;
bool host_power_scanner = false;
const char *app_carrier_name(rfvd_carrier_t c) { return (c < CARRIER_COUNT) ? s_names[c] : "?"; }
void app_set_carrier(rfvd_carrier_t c) { if (c < CARRIER_COUNT && s_app_real.state != APP_RECORDING) s_app_real.carrier = c; }
void app_set_scanner_mode(bool on) { s_app_real.scanner_mode = on; host_power_scanner = on; }
void app_get_status(app_status_t *out) { *out = s_app_real; }
rfvd_carrier_t host_app_carrier(void) { return s_app_real.carrier; }
bool host_app_scanner(void) { return s_app_real.scanner_mode; }
int app_mark(void) { return 0; }
int app_record_start(void) { return 0; }
int app_record_stop(void) { return 0; }
int app_selftest_run(rfvd_selftest_t *out, uint32_t max, uint32_t *count) { (void)out; (void)max; *count = 0; return 0; }

/* ---- power, battery, temperatures */
bool power_scanner_mode(void) { return host_power_scanner; }
bool power_screen_allowed(void) { return !host_power_scanner; }      /* power_api.h: false in scanner mode */
rfvd_power_mode_t power_mode(void) { return (rfvd_power_mode_t)0; }
int power_request(rfvd_power_mode_t m) { (void)m; return 0; }
void battery_get(rfvd_battery_status_t *out) { memset(out, 0, sizeof *out); }
void temps_get(rfvd_temps_t *out) { memset(out, 0, sizeof *out); }
const rfvd_thresholds_t *thresholds_get(void) { return NULL; }

/* ---- storage, signal, calibration, usb */
sd_state_t sd_state(void) { return SD_MOUNTED; }
uint64_t sd_free_bytes(void) { return 14200000000ull; }
int rec_file_list_sessions(rec_session_info_t *out, uint32_t max, uint32_t *count) { (void)out; (void)max; *count = 0; return 0; }
void rec_pipeline_get_status(rec_status_t *out) { memset(out, 0, sizeof *out); }
void dsp_get_live(dsp_live_t *out) { memset(out, 0, sizeof *out); }
static cal_record_t s_cal;
const cal_record_t *cal_active(void) { return &s_cal; }
float cal_session_gain_current(void) { return 1.0f; }
bool usbcdc_connected(void) { return false; }
size_t log_read(char *dst, size_t max) { (void)dst; (void)max; return 0; }
void log_printf(const char *fmt, ...) { va_list ap; va_start(ap, fmt); printf("    [log] "); vprintf(fmt, ap); va_end(ap); }

/* ---- buttons: a queue the test fills */
static btn_event_t q[16]; static int qn = 0, qh = 0; static bool act = false;
void host_press(btn_event_t e) { q[(qh + qn++) % 16] = e; act = true; }
btn_event_t buttons_get_event(void) { if (!qn) return BTN_EVT_NONE; btn_event_t e = q[qh]; qh = (qh + 1) % 16; qn--; return e; }
bool buttons_take_activity(void) { bool a = act; act = false; return a; }
void buttons_swallow_held(void) {}
void buttons_set_wake_swallow(bool on) { (void)on; }
uint32_t buttons_dropped(void) { return 0; }

/* ---- display, touch, UI power */
int uipwr_on(void) { return 0; }
void uipwr_off(void) {}
void uipwr_cut(void) {}
bool uipwr_is_on(void) { return true; }
bool uipwr_fault(void) { return false; }
int disp_init(void) { return 0; }
void disp_sleep(bool s) { (void)s; }
void backlight_init(void) {}
void backlight_set(uint8_t p) { (void)p; }
int touch_init(void) { return -1; }        /* no touch panel: buttons only */
void touch_off(void) {}
bool touch_read(touch_point_t *p) { (void)p; return false; }
void touch_get_info(touch_info_t *out) { memset(out, 0, sizeof *out); }

/* ---- drawing: remember the newest text drawn at each position */
#define NT 400
typedef struct { uint16_t x, y; char s[64]; } drawn_t;
drawn_t host_drawn[NT]; int host_ndrawn = 0;
static void remember(uint16_t x, uint16_t y, const char *s)
{
    for (int i = 0; i < host_ndrawn; i++)
        if (host_drawn[i].x == x && host_drawn[i].y == y) { snprintf(host_drawn[i].s, 64, "%s", s); return; }
    if (host_ndrawn < NT) { host_drawn[host_ndrawn].x = x; host_drawn[host_ndrawn].y = y; snprintf(host_drawn[host_ndrawn].s, 64, "%s", s); host_ndrawn++; }
}
void gfx_text(uint16_t x, uint16_t y, const char *s, gfx_font_t f, uint16_t fg, uint16_t bg) { (void)f; (void)fg; (void)bg; remember(x, y, s); }
void gfx_text_center(uint16_t y, const char *s, gfx_font_t f, uint16_t fg, uint16_t bg) { (void)f; (void)fg; (void)bg; remember(9999, y, s); }
uint16_t gfx_text_width(const char *s, gfx_font_t f) { return (uint16_t)(strlen(s) * (f == FONT_8 ? 5 : f == FONT_12 ? 7 : f == FONT_16 ? 11 : 14)); }
void gfx_fill_rect(uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint16_t c)
{   /* a filled rectangle wipes the texts inside it, as on the panel */
    (void)c;
    for (int i = 0; i < host_ndrawn; i++)
        if (host_drawn[i].x != 9999 && host_drawn[i].x >= x && host_drawn[i].x < x + w && host_drawn[i].y >= y && host_drawn[i].y < y + h) host_drawn[i].s[0] = 0;
}
void gfx_rect(uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint16_t c) { (void)x; (void)y; (void)w; (void)h; (void)c; }
void gfx_bar(uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint8_t p, uint16_t fg, uint16_t bg) { (void)x; (void)y; (void)w; (void)h; (void)p; (void)fg; (void)bg; }
