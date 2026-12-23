#!/usr/bin/env python3
import Xlib
import Xlib.display
import Xlib.X
import evdev
from evdev import UInput, ecodes
import threading
import select
import signal
import os
import struct
from Xlib.ext import xinput

KEYCODE_MAP = {
    9: ecodes.KEY_ESC, 10: ecodes.KEY_1, 11: ecodes.KEY_2, 12: ecodes.KEY_3,
    13: ecodes.KEY_4, 14: ecodes.KEY_5, 15: ecodes.KEY_6, 16: ecodes.KEY_7,
    17: ecodes.KEY_8, 18: ecodes.KEY_9, 19: ecodes.KEY_0,
    20: ecodes.KEY_MINUS, 21: ecodes.KEY_EQUAL, 22: ecodes.KEY_BACKSPACE,
    23: ecodes.KEY_TAB, 24: ecodes.KEY_Q, 25: ecodes.KEY_W, 26: ecodes.KEY_E,
    27: ecodes.KEY_R, 28: ecodes.KEY_T, 29: ecodes.KEY_Y, 30: ecodes.KEY_U,
    31: ecodes.KEY_I, 32: ecodes.KEY_O, 33: ecodes.KEY_P,
    36: ecodes.KEY_ENTER, 37: ecodes.KEY_LEFTCTRL, 38: ecodes.KEY_A,
    39: ecodes.KEY_S, 40: ecodes.KEY_D, 41: ecodes.KEY_F, 42: ecodes.KEY_G,
    43: ecodes.KEY_H, 44: ecodes.KEY_J, 45: ecodes.KEY_K, 46: ecodes.KEY_L,
    47: ecodes.KEY_SEMICOLON, 48: ecodes.KEY_APOSTROPHE,
    49: ecodes.KEY_GRAVE, 50: ecodes.KEY_LEFTSHIFT,
    51: ecodes.KEY_BACKSLASH, 52: ecodes.KEY_Z, 53: ecodes.KEY_X,
    54: ecodes.KEY_C, 55: ecodes.KEY_V, 56: ecodes.KEY_B, 57: ecodes.KEY_N,
    58: ecodes.KEY_M, 59: ecodes.KEY_COMMA, 60: ecodes.KEY_DOT,
    61: ecodes.KEY_SLASH, 62: ecodes.KEY_RIGHTSHIFT,
    64: ecodes.KEY_LEFTALT, 65: ecodes.KEY_SPACE,
    66: ecodes.KEY_CAPSLOCK, 67: ecodes.KEY_F1, 68: ecodes.KEY_F2,
    69: ecodes.KEY_F3, 70: ecodes.KEY_F4, 71: ecodes.KEY_F5,
    72: ecodes.KEY_F6, 73: ecodes.KEY_F7, 74: ecodes.KEY_F8,
    75: ecodes.KEY_F9, 76: ecodes.KEY_F10, 77: ecodes.KEY_NUMLOCK,
    82: ecodes.KEY_KPMINUS, 86: ecodes.KEY_KPPLUS,
    95: ecodes.KEY_F11, 96: ecodes.KEY_F12,
    105: ecodes.KEY_RIGHTCTRL, 108: ecodes.KEY_RIGHTALT,
    133: ecodes.KEY_LEFTMETA, 134: ecodes.KEY_RIGHTMETA,
    113: ecodes.KEY_HOME, 114: ecodes.KEY_UP, 115: ecodes.KEY_PAGEUP,
    116: ecodes.KEY_LEFT, 117: ecodes.KEY_RIGHT, 118: ecodes.KEY_END,
    119: ecodes.KEY_DOWN, 120: ecodes.KEY_PAGEDOWN,
    121: ecodes.KEY_INSERT, 122: ecodes.KEY_DELETE,
}

CAPABILITIES = {ecodes.EV_KEY: list(set(KEYCODE_MAP.values()))}

def x11_listener(display_name, uinput_dev, stop_event):
    d = Xlib.display.Display(display_name)
    root = d.screen().root

    # Initialize XInput2
    d.xinput_query_version()

    # Find Virtual core XTEST keyboard ID
    xtest_kbd_id = None
    devices = d.xinput_query_device(xinput.AllDevices)
    for dev in devices.devices:
        if dev.name == "Virtual core XTEST keyboard":
            xtest_kbd_id = dev.deviceid
            break

    if xtest_kbd_id is None:
        print("XTEST keyboard not found, falling back to AllMasterDevices")
        xtest_kbd_id = xinput.AllMasterDevices

    # Select RawKeyPress and RawKeyRelease for XTEST device specifically (passive)
    mask = xinput.RawKeyPressMask | xinput.RawKeyReleaseMask
    root.xinput_select_events([(xtest_kbd_id, mask)])
    d.sync()

    print(f"XInput2 listener started for XTEST device {xtest_kbd_id} on {display_name}")

    while not stop_event.is_set():
        while d.pending_events():
            ev = d.next_event()
            if ev.type == d.extension_event.GenericEvent:
                if ev.evtype == xinput.RawKeyPress:
                    deviceid, _, detail = struct.unpack('<HIH', ev._data['data'][:8])
                    linux_code = KEYCODE_MAP.get(detail)
                    if linux_code is not None:
                        uinput_dev.write(ecodes.EV_KEY, linux_code, 1)
                        uinput_dev.syn()
                elif ev.evtype == xinput.RawKeyRelease:
                    deviceid, _, detail = struct.unpack('<HIH', ev._data['data'][:8])
                    linux_code = KEYCODE_MAP.get(detail)
                    if linux_code is not None:
                        uinput_dev.write(ecodes.EV_KEY, linux_code, 0)
                        uinput_dev.syn()
        # Drain Xlib's local queue before blocking on its socket.
        # The timeout bounds shutdown latency when the tablet is idle.
        if not stop_event.is_set():
            select.select([d.fileno()], [], [], 1.0)

    d.close()

def main():
    display_name = os.environ.get('DISPLAY', ':1')
    stop_event = threading.Event()

    def sigterm(signum, frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, sigterm)
    signal.signal(signal.SIGINT, sigterm)

    uinput_dev = UInput(CAPABILITIES, name='ugee-express-key-bridge', vendor=0x28BD, product=0x091F)
    print(f"ugee-key-bridge started, forwarding X11 XTEST events from {display_name}")

    x11_thread = threading.Thread(target=x11_listener, args=(display_name, uinput_dev, stop_event), daemon=True)
    x11_thread.start()

    while x11_thread.is_alive() and not stop_event.wait(1):
        pass
    x11_thread.join(timeout=1.2)
    uinput_dev.close()
    if not stop_event.is_set():
        raise SystemExit("X11 listener exited")
    print("ugee-key-bridge stopped")

if __name__ == '__main__':
    main()
