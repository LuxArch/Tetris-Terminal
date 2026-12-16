"""Probe 1: what kind of console window does CREATE_NEW_CONSOLE spawn, and can
we find it by title? Also: DPI awareness inheritance."""
import ctypes
import ctypes.wintypes as wt
import subprocess
import sys
import time

u32 = ctypes.windll.user32

CHILD = r'''
import ctypes, sys, time
u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
# unique title
title = "SPIKE-CHILD-PROBE1"
k32.SetConsoleTitleW(title)
# who am I attached to?
hwnd = u32.FindWindowW(None, title)
print(f"child: FindWindowW -> {hwnd}", flush=True)
# console handle + default screen buffer info
h = k32.GetStdHandle(-10)  # STD_OUTPUT_HANDLE
class CSBI(ctypes.Structure):
    _fields_ = [("dwSize", wt.COORD), ("dwCursorPosition", wt.COORD),
                ("wAttributes", wt.WORD), ("srWindow", wt.SMALL_RECT),
                ("dwMaximumWindowSize", wt.COORD)]
info = CSBI()
print(f"child: GetConsoleScreenBufferInfo ok={k32.GetConsoleScreenBufferInfo(h, ctypes.byref(info))}", flush=True)
print(f"child: buffer={info.dwSize.X}x{info.dwSize.Y} viewport={info.srWindow.Right-info.srWindow.Left+1}x{info.srWindow.Bottom-info.srWindow.Top+1}", flush=True)
print(f"child: dpi={u32.GetDpiForWindow(hwnd) if hwnd else 'n/a'}", flush=True)
time.sleep(30)
'''

def main():
    # master: NOT dpi aware yet; child will be spawned without explicit awareness
    p = subprocess.Popen([sys.executable, "-c", CHILD],
                         creationflags=subprocess.CREATE_NEW_CONSOLE,
                         stdout=subprocess.PIPE)
    # wait for child's FindWindowW result on its stdout pipe
    deadline = time.time() + 10
    lines = []
    while time.time() < deadline:
        line = p.stdout.readline()
        if not line:
            break
        lines.append(line.decode("latin-1").strip())
        if len(lines) >= 4:
            break
    print("master saw child report:")
    for l in lines:
        print("  ", l)

    # master tries to find the window itself
    hwnd = u32.FindWindowW(None, "SPIKE-CHILD-PROBE1")
    print(f"master: FindWindowW(None, title) -> {hwnd}")
    # window class of that hwnd
    buf = ctypes.create_unicode_buffer(256)
    if hwnd:
        u32.GetClassNameW(hwnd, buf, 256)
        print(f"master: window class = {buf.value!r}")
        r = wt.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        print(f"master: GetWindowRect = {r.left},{r.top} {r.right-r.left}x{r.bottom-r.top}")
        cr = wt.RECT()
        u32.GetClientRect(hwnd, ctypes.byref(cr))
        print(f"master: GetClientRect = {cr.right-cr.left}x{cr.bottom-cr.top}")
        style = u32.GetWindowLongW(hwnd, -16)  # GWL_STYLE
        ex = u32.GetWindowLongW(hwnd, -20)     # GWL_EXSTYLE
        print(f"master: style=0x{style:08X} exstyle=0x{ex:08X}")
        print(f"master: dpi={u32.GetDpiForWindow(hwnd)}")
        # DWM frame bounds
        DWMWA_EXTENDED_FRAME_BOUNDS = 9
        fb = wt.RECT()
        hr = u32.DwmGetWindowAttribute(ctypes.c_void_p(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS,
                                       ctypes.byref(fb), ctypes.sizeof(fb))
        if hr == 0:
            print(f"master: frame bounds = {fb.left},{fb.top} {fb.right-fb.left}x{fb.bottom-fb.top}")
            print(f"master: gap L={fb.left-r.left} T={fb.top-r.top} R={r.right-fb.right} B={r.bottom-fb.bottom}")
        else:
            print(f"master: DwmGetWindowAttribute failed hr=0x{hr:08X}")
    p.terminate()

if __name__ == "__main__":
    main()