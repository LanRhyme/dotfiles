#define _POSIX_C_SOURCE 200809L
/*
 * wlr_pointer.c — zwlr_virtual_pointer_manager_v1 v2 绝对坐标鼠标注入
 *
 * 用法（坐标为该输出内的逻辑坐标，extent 传该输出逻辑宽高）:
 *   wlr_pointer [--output NAME] [--extent W H] [--hold MS] test
 *   wlr_pointer ... move X Y
 *   wlr_pointer ... click X Y [--button left|middle|right]
 *   wlr_pointer ... click-here [--button left|middle|right]
 *   wlr_pointer ... drag X1 Y1 X2 Y2 [--button left|middle|right] [--steps N]
 *   wlr_pointer ... scroll N          (N>0 向上, N<0 向下)
 *
 * 说明:
 *   - 每步事件后 wl_display_roundtrip，确认 compositor 已处理
 *   - niri 的绝对坐标换算: 屏幕坐标 = x * output_width / ext_w
 *     因此 x 必须 < ext_w，x == ext_w 会落到右边界之外
 *   - niri 26.04 滚轮顺序: axis_discrete -> axis_source -> frame
 *   - 协议未指定输出时按所有输出包围盒映射，这里建议显式给 --output
 */
#include <errno.h>
#include <linux/input-event-codes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include "virtual-pointer-client-protocol.h"

#define MAX_OUTPUTS 8

struct out_info {
    struct wl_output *obj;
    char name[64];
};

static struct zwlr_virtual_pointer_manager_v1 *manager;
static uint32_t manager_version;
static struct out_info outs[MAX_OUTPUTS];
static int nouts;

static uint32_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)(ts.tv_sec * 1000u + ts.tv_nsec / 1000000u);
}

static void msleep(long ms) {
    struct timespec t = { ms / 1000, (ms % 1000) * 1000000L };
    nanosleep(&t, NULL);
}

static void reg_global(void *data, struct wl_registry *reg, uint32_t name,
                       const char *iface, uint32_t version) {
    (void)data;
    if (strcmp(iface, zwlr_virtual_pointer_manager_v1_interface.name) == 0) {
        if (!manager) {
            uint32_t v = version < 2 ? version : 2;
            manager = wl_registry_bind(reg, name,
                                       &zwlr_virtual_pointer_manager_v1_interface, v);
            manager_version = v;
        }
    } else if (strcmp(iface, wl_output_interface.name) == 0 && nouts < MAX_OUTPUTS) {
        uint32_t v = version < 4 ? version : 4;
        struct out_info *o = &outs[nouts++];
        o->obj = wl_registry_bind(reg, name, &wl_output_interface, v);
        o->name[0] = '\0';
    } else if (strcmp(iface, wl_seat_interface.name) == 0) {
        /* 默认 seat 传 NULL 即可，不绑定 wl_seat */
    }
}

static void reg_remove(void *data, struct wl_registry *reg, uint32_t name) {
    (void)data; (void)reg; (void)name;
}

static const struct wl_registry_listener reg_listener = { reg_global, reg_remove };

static void out_geometry(void *d, struct wl_output *o, int32_t x, int32_t y,
                         int32_t pw, int32_t ph, int32_t sub, const char *make,
                         const char *model, int32_t tr) {
    (void)d; (void)o; (void)x; (void)y; (void)pw; (void)ph;
    (void)sub; (void)make; (void)model; (void)tr;
}
static void out_mode(void *d, struct wl_output *o, uint32_t f,
                     int32_t w, int32_t h, int32_t r) {
    (void)d; (void)o; (void)f; (void)w; (void)h; (void)r;
}
static void out_done(void *d, struct wl_output *o) { (void)d; (void)o; }
static void out_scale(void *d, struct wl_output *o, int32_t s) { (void)d; (void)o; (void)s; }
static void out_name_ev(void *d, struct wl_output *o, const char *name) {
    (void)o;
    struct out_info *info = d;
    snprintf(info->name, sizeof info->name, "%s", name);
}
static void out_desc(void *d, struct wl_output *o, const char *desc) {
    (void)d; (void)o; (void)desc;
}
static const struct wl_output_listener out_listener = {
    out_geometry, out_mode, out_done, out_scale, out_name_ev, out_desc
};

static int str_to_button(const char *s) {
    if (!strcmp(s, "left") || !strcmp(s, "1")) return BTN_LEFT;
    if (!strcmp(s, "right") || !strcmp(s, "3")) return BTN_RIGHT;
    if (!strcmp(s, "middle") || !strcmp(s, "2")) return BTN_MIDDLE;
    return -1;
}

int main(int argc, char **argv) {
    const char *want_output = NULL;
    int ext_w = 0, ext_h = 0, hold = 80;
    int button = BTN_LEFT, scroll_n = 0, steps = 20;
    int x1 = 0, y1 = 0, x2 = 0, y2 = 0;
    const char *pos[5];
    int npos = 0;

    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        if (!strcmp(a, "--output") && i + 1 < argc) want_output = argv[++i];
        else if (!strcmp(a, "--extent") && i + 2 < argc) {
            ext_w = atoi(argv[++i]); ext_h = atoi(argv[++i]);
        } else if (!strcmp(a, "--hold") && i + 1 < argc) hold = atoi(argv[++i]);
        else if (!strcmp(a, "--steps") && i + 1 < argc) {
            steps = atoi(argv[++i]);
            if (steps < 1 || steps > 200) { fprintf(stderr, "bad steps\n"); return 2; }
        }
        else if (!strcmp(a, "--button") && i + 1 < argc) {
            button = str_to_button(argv[++i]);
            if (button < 0) { fprintf(stderr, "bad button\n"); return 2; }
        } else if (!strncmp(a, "--", 2)) {
            fprintf(stderr, "unknown option %s\n", a); return 2;
        } else if (npos < 5) pos[npos++] = a;
        else { fprintf(stderr, "too many args\n"); return 2; }
    }
    if (npos < 1) {
        fprintf(stderr, "usage: wlr_pointer [--output NAME] [--extent W H] [--hold MS] {test|move X Y|click X Y|click-here|drag X1 Y1 X2 Y2|scroll N}\n");
        return 2;
    }
    const char *cmd = pos[0];

    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy) { fprintf(stderr, "wl_display_connect failed: %s\n", strerror(errno)); return 1; }
    struct wl_registry *reg = wl_display_get_registry(dpy);
    wl_registry_add_listener(reg, &reg_listener, NULL);
    if (wl_display_roundtrip(dpy) < 0) { fprintf(stderr, "registry roundtrip failed\n"); return 1; }
    if (!manager) {
        fprintf(stderr, "compositor does not advertise zwlr_virtual_pointer_manager_v1\n");
        return 1;
    }
    for (int i = 0; i < nouts; i++) wl_output_add_listener(outs[i].obj, &out_listener, &outs[i]);
    if (wl_display_roundtrip(dpy) < 0) { fprintf(stderr, "output roundtrip failed\n"); return 1; }

    struct out_info *out = NULL;
    if (want_output) {
        for (int i = 0; i < nouts; i++)
            if (!strcmp(outs[i].name, want_output)) { out = &outs[i]; break; }
        if (!out) { fprintf(stderr, "output %s not found\n", want_output); return 1; }
    } else if (nouts > 0) {
        out = &outs[0];
    }

    if (!strcmp(cmd, "test")) {
        printf("manager version=%u outputs=", manager_version);
        for (int i = 0; i < nouts; i++) printf("%s%s", i ? "," : "", outs[i].name[0] ? outs[i].name : "?");
        printf(" selected=%s\n", out ? out->name : "(none)");
        return 0;
    }

    if (ext_w <= 0 || ext_h <= 0) { fprintf(stderr, "--extent W H required\n"); return 2; }
    int x = 0, y = 0;
    if (!strcmp(cmd, "move") || !strcmp(cmd, "click")) {
        if (npos < 3) { fprintf(stderr, "missing X Y\n"); return 2; }
        x = atoi(pos[1]); y = atoi(pos[2]);
        if (x < 0 || y < 0 || x >= ext_w || y >= ext_h) {
            fprintf(stderr, "coords (%d,%d) outside extent %dx%d\n", x, y, ext_w, ext_h);
            return 2;
        }
    } else if (!strcmp(cmd, "drag")) {
        if (npos < 5) { fprintf(stderr, "missing X1 Y1 X2 Y2\n"); return 2; }
        x1 = atoi(pos[1]); y1 = atoi(pos[2]); x2 = atoi(pos[3]); y2 = atoi(pos[4]);
        if (x1 < 0 || y1 < 0 || x1 >= ext_w || y1 >= ext_h ||
            x2 < 0 || y2 < 0 || x2 >= ext_w || y2 >= ext_h) {
            fprintf(stderr, "drag coords outside extent %dx%d\n", ext_w, ext_h);
            return 2;
        }
    } else if (!strcmp(cmd, "scroll")) {
        if (npos < 2) { fprintf(stderr, "missing N\n"); return 2; }
        scroll_n = atoi(pos[1]);
    } else if (!strcmp(cmd, "click-here")) {
        /* no coords */
    } else {
        fprintf(stderr, "unknown cmd %s\n", cmd); return 2;
    }

    struct zwlr_virtual_pointer_v1 *vp;
    if (manager_version >= 2) {
        vp = zwlr_virtual_pointer_manager_v1_create_virtual_pointer_with_output(manager, NULL, out ? out->obj : NULL);
    } else {
        vp = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(manager, NULL);
    }
    if (!vp) { fprintf(stderr, "create_virtual_pointer failed\n"); return 1; }
    if (wl_display_roundtrip(dpy) < 0) { fprintf(stderr, "pointer create failed\n"); return 1; }

    if (!strcmp(cmd, "move") || !strcmp(cmd, "click")) {
        zwlr_virtual_pointer_v1_motion_absolute(vp, now_ms(), (uint32_t)x, (uint32_t)y,
                                                (uint32_t)ext_w, (uint32_t)ext_h);
        zwlr_virtual_pointer_v1_frame(vp);
        wl_display_roundtrip(dpy);
        msleep(55);
    }
    if (!strcmp(cmd, "click") || !strcmp(cmd, "click-here")) {
        zwlr_virtual_pointer_v1_button(vp, now_ms(), (uint32_t)button,
                                       WL_POINTER_BUTTON_STATE_PRESSED);
        zwlr_virtual_pointer_v1_frame(vp);
        wl_display_roundtrip(dpy);
        msleep(45);
        zwlr_virtual_pointer_v1_button(vp, now_ms(), (uint32_t)button,
                                       WL_POINTER_BUTTON_STATE_RELEASED);
        zwlr_virtual_pointer_v1_frame(vp);
        wl_display_roundtrip(dpy);
        msleep(35);
    }
    if (!strcmp(cmd, "drag")) {
        zwlr_virtual_pointer_v1_motion_absolute(vp, now_ms(), (uint32_t)x1, (uint32_t)y1,
                                                (uint32_t)ext_w, (uint32_t)ext_h);
        zwlr_virtual_pointer_v1_frame(vp);
        wl_display_roundtrip(dpy);
        msleep(80);
        zwlr_virtual_pointer_v1_button(vp, now_ms(), (uint32_t)button,
                                       WL_POINTER_BUTTON_STATE_PRESSED);
        zwlr_virtual_pointer_v1_frame(vp);
        wl_display_roundtrip(dpy);
        msleep(90);
        for (int i = 1; i <= steps; i++) {
            int cx = x1 + (int)((long long)(x2 - x1) * i / steps);
            int cy = y1 + (int)((long long)(y2 - y1) * i / steps);
            zwlr_virtual_pointer_v1_motion_absolute(vp, now_ms(), (uint32_t)cx, (uint32_t)cy,
                                                    (uint32_t)ext_w, (uint32_t)ext_h);
            zwlr_virtual_pointer_v1_frame(vp);
            wl_display_roundtrip(dpy);
            msleep(18);
        }
        msleep(120);
        zwlr_virtual_pointer_v1_button(vp, now_ms(), (uint32_t)button,
                                       WL_POINTER_BUTTON_STATE_RELEASED);
        zwlr_virtual_pointer_v1_frame(vp);
        wl_display_roundtrip(dpy);
        msleep(60);
    }
    if (!strcmp(cmd, "scroll") && scroll_n != 0) {
        /* CLI: 正数向上 => wl_pointer 轴值取负 (niri 里正值向下) */
        int steps = scroll_n > 0 ? scroll_n : -scroll_n;
        int dir = scroll_n > 0 ? -1 : 1;
        for (int i = 0; i < steps; i++) {
            zwlr_virtual_pointer_v1_axis_discrete(vp, now_ms(),
                WL_POINTER_AXIS_VERTICAL_SCROLL, wl_fixed_from_int(10 * dir), dir);
            zwlr_virtual_pointer_v1_axis_source(vp, WL_POINTER_AXIS_SOURCE_WHEEL);
            zwlr_virtual_pointer_v1_frame(vp);
            wl_display_roundtrip(dpy);
            msleep(30);
        }
    }

    if (!strcmp(cmd, "move")) printf("moved %d %d\n", x, y);
    else if (!strcmp(cmd, "click")) printf("clicked %d %d button=%d\n", x, y, button);
    else if (!strcmp(cmd, "click-here")) printf("clicked here button=%d\n", button);
    else if (!strcmp(cmd, "drag")) printf("dragged %d,%d -> %d,%d\n", x1, y1, x2, y2);
    else if (!strcmp(cmd, "scroll")) printf("scrolled %d\n", scroll_n);
    fflush(stdout);

    if (hold > 0) msleep(hold);
    zwlr_virtual_pointer_v1_destroy(vp);
    zwlr_virtual_pointer_manager_v1_destroy(manager);
    for (int i = 0; i < nouts; i++) if (outs[i].obj) wl_output_destroy(outs[i].obj);
    wl_registry_destroy(reg);
    wl_display_roundtrip(dpy);
    wl_display_disconnect(dpy);
    return 0;
}
