"""Probe 3 child: classic conhost measurements. Run via conhost.exe by probe3.py.
Writes everything to probe3_report.txt (stdout goes to the console window)."""
import ctypes
import ctypes.wintypes as wt
import sys
import time
import traceback

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
dwm = ctypes.WinDLL("dwmapi")


class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]


k32.GetConsoleScreenBufferInfo.argtypes = [wt.HANDLE, ctypes.POINTER(None)]
k32.GetConsoleScreenBufferInfo.restype = wt.BOOL
k32.SetConsoleScreenBufferSize.argtypes = [wt.HANDLE, ctypes.POINTER(COORD)]
k32.SetConsoleScreenBufferSize.restype = wt.BOOL
k32.GetCurrentConsoleFont.argtypes = [wt.HANDLE, wt.BOOL, ctypes.c_void_p]
k32.GetCurrentConsoleFont.restype = wt.BOOL
k32.SetConsoleWindowInfo.argtypes = [wt.HANDLE, wt.BOOL, ctypes.c_void_p]
k32.SetConsoleWindowInfo.restype = wt.BOOL

TITLE = "SPIKE-P3"
import os
REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe3_report.txt")
f = open(REPORT, "w", encoding="utf-8")
out0 = lambda *p: (f.write(" ".join(str(x) for x in p) + "\n"), f.flush())
out0(f"child: pid={os.getpid()} cwd={os.getcwd()} argv={sys.argv}")


def out(*parts, flush=True):
    f.write(" ".join(str(p) for p in parts) + "\n")
    f.flush()


class CSBI(ctypes.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                ("wAttributes", wt.WORD), ("srWindow", wt.SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]


class CFI(ctypes.Structure):
    _fields_ = [("nFont", wt.DWORD), ("dwFontSize", COORD)]


def csbi():
    info = CSBI()
    k32.GetConsoleScreenBufferInfo(k32.GetStdHandle(-10), ctypes.byref(info))
    return info


def rect(hw):
    r = wt.RECT()
    u32.GetWindowRect(hw, ctypes.byref(r))
    return r


def client(hw):
    r = wt.RECT()
    u32.GetClientRect(hw, ctypes.byref(r))
    return r


def frame_bounds(hw):
    fb = wt.RECT()
    hr = dwm.DwmGetWindowAttribute(ctypes.c_void_p(hw), 9, ctypes.byref(fb), ctypes.sizeof(fb))
    return fb, hr


def main():
    ok = k32.SetConsoleTitleW(TITLE)
    out(f"child: pid={__import__('os').getpid()} SetConsoleTitleW -> {ok}")

    hwnd = 0
    for _ in range(50):
        hwnd = u32.FindWindowW(None, TITLE)
        if hwnd:
            break
        time.sleep(0.1)
    out("child: hwnd =", hwnd)
    if not hwnd:
        return

    i0 = csbi()
    cfi = CFI()
    k32.GetCurrentConsoleFont(k32.GetStdHandle(-10), False, ctypes.byref(cfi))
    r0, c0 = rect(hwnd), client(hwnd)
    out(f"child: buffer={i0.dwSize.X}x{i0.dwSize.Y} "
        f"viewport={i0.srWindow.Right - i0.srWindow.Left + 1}x{i0.srWindow.Bottom - i0.srWindow.Top + 1} "
        f"maxwin={i0.dwMaximumWindowSize.X}x{i0.dwMaximumWindowSize.Y}")
    out(f"child: font nFont={cfi.nFont} dwFontSize={cfi.dwFontSize.X}x{cfi.dwFontSize.Y}")
    out(f"child: pre-strip rect={r0.right - r0.left}x{r0.bottom - r0.top} "
        f"client={c0.right - c0.left}x{c0.bottom - c0.top} dpi={u32.GetDpiForWindow(hwnd)}")

    # --- strip frame ---
    style = u32.GetWindowLongW(hwnd, -16)
    new_style = (style & ~0x00C00000 & ~0x00040000 & ~0x00080000 & ~0x00020000 & ~0x00010000)
    u32.SetWindowLongW(hwnd, -16, new_style)
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOZORDER = 0x0004
    SWP_FRAMECHANGED = 0x0020
    SWP_NOACTIVATE = 0x0010
    u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                     SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_FRAMECHANGED | SWP_NOACTIVATE)
    time.sleep(0.3)
    style2 = u32.GetWindowLongW(hwnd, -16)
    r1, c1 = rect(hwnd), client(hwnd)
    fb1, hr1 = frame_bounds(hwnd)
    out(f"child: post-strip style=0x{style2:08X} rect={r1.right - r1.left}x{r1.bottom - r1.top} "
        f"client={c1.right - c1.left}x{c1.bottom - c1.top}")
    out(f"child: post-strip framebounds={fb1.left},{fb1.top} {fb1.right - fb1.left}x{fb1.bottom - fb1.top} "
        f"hr=0x{hr1:08X} gap L={fb1.left - r1.left} T={fb1.top - r1.top} "
        f"R={r1.right - fb1.right} B={r1.bottom - fb1.bottom}")

    # --- resize tracking: does srWindow (viewport) follow window resizes? ---
    for (w, h) in [(500, 400), (300, 250), (700, 300)]:
        u32.SetWindowPos(hwnd, 0, 20, 20, w, h, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(0.25)
        i = csbi()
        rr, cc = rect(hwnd), client(hwnd)
        out(f"child: req {w}x{h} -> actual rect {rr.right - rr.left}x{rr.bottom - rr.top} "
            f"client {cc.right - cc.left}x{cc.bottom - cc.top} "
            f"viewport {(i.srWindow.Right - i.srWindow.Left + 1)}x{(i.srWindow.Bottom - i.srWindow.Top + 1)} "
            f"buffer {i.dwSize.X}x{i.dwSize.Y}")

    # --- buffer size behavior ---
    err = k32.SetConsoleScreenBufferSize(k32.GetStdHandle(-10), ctypes.byref(COORD(10, 10)))
    out(f"child: SetConsoleScreenBufferSize(10,10) -> {err} err={k32.GetLastError()}")
    err = k32.SetConsoleScreenBufferSize(k32.GetStdHandle(-10), ctypes.byref(COORD(150, 150)))
    out(f"child: SetConsoleScreenBufferSize(150,150) -> {err} err={k32.GetLastError()}")
    i = csbi()
    out(f"child: now buffer={i.dwSize.X}x{i.dwSize.Y} "
        f"viewport={(i.srWindow.Right - i.srWindow.Left + 1)}x{(i.srWindow.Bottom - i.srWindow.Top + 1)}")

    # --- min size scan ---
    out("child: min-size scan (req -> actual):")
    for w in [800, 400, 200, 120, 80, 40, 20, 10]:
        u32.SetWindowPos(hwnd, 0, 20, 20, w, 300, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(0.1)
        rr = rect(hwnd)
        out(f"  w={w} -> {rr.right - rr.left}")
    for h in [600, 300, 150, 80, 40, 20, 10]:
        u32.SetWindowPos(hwnd, 0, 20, 20, 300, h, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(0.1)
        rr = rect(hwnd)
        out(f"  h={h} -> {rr.bottom - rr.top}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        out(traceback.format_exc())
    finally:
        f.flush()
    time.sleep(60)