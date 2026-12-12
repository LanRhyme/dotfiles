/* x11_probe.c — 鼠标注入的自检靶子（X11 窗口，点中就把事件打到 stdout）
 *
 * 为什么要它：XTEST / uinput 到底有没有把按键送到客户端，光看光标位置
 * 不足以证明，需要一个会自己报数的窗口
 *
 * 用法
 *   gcc -O2 -o /tmp/x11_probe x11_probe.c -lX11
 *   /tmp/x11_probe 400 300 &          # 开一个 400x300、标题 dsh-mouse-probe 的窗口
 *   desk.py xwin --match dsh-mouse-probe   # 拿它的屏幕坐标
 *   desk.py click 中心坐标 --app dsh-mouse-probe
 *   → 靶子 stdout 打印 BUTTON 1 at x,y
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <X11/Xlib.h>

int main(int argc, char **argv) {
    int w = argc > 1 ? atoi(argv[1]) : 400;
    int h = argc > 2 ? atoi(argv[2]) : 300;
    Display *dpy = XOpenDisplay(NULL);
    if (!dpy) { fprintf(stderr, "no display\n"); return 1; }
    Window root = DefaultRootWindow(dpy);
    Window win = XCreateSimpleWindow(dpy, root, 0, 0, w, h, 2,
                                     BlackPixel(dpy, 0), WhitePixel(dpy, 0));
    XStoreName(dpy, win, "dsh-mouse-probe");
    XSelectInput(dpy, win, ButtonPressMask | ButtonReleaseMask |
                           PointerMotionMask | ExposureMask | KeyPressMask);
    XMapWindow(dpy, win);
    XFlush(dpy);
    printf("READY %dx%d\n", w, h);
    fflush(stdout);

    for (;;) {
        XEvent ev;
        XNextEvent(dpy, &ev);
        switch (ev.type) {
        case ButtonPress:
            printf("BUTTON %u at %d,%d\n", ev.xbutton.button, ev.xbutton.x, ev.xbutton.y);
            fflush(stdout);
            break;
        case KeyPress:
            printf("KEY DONE\n");
            fflush(stdout);
            XCloseDisplay(dpy);
            return 0;
        default:
            break;
        }
    }
}
