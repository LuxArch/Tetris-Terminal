"""Probe 4 child: launched via `conhost.exe python probe4_child.py`.
Figures out how the child can talk to its own console window, and measures cell size.
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import time
import traceback

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
dwm = ctypes.WinDLL("dwmapi")


class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]


class CSBI(ctypes.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                ("wAttributes", wt.WORD), ("srWindow", wt.SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]


class CFI(ctypes.Structure):
    _fields_ = [("nFont", wt.DWORD), ("dwFontSize", COORD)]


k32.GetConsoleScreenBufferInfo.argtypes = [wt.HANDLE, ctypes.POINTER(CSBI)]
k32.GetConsoleScreenBufferInfo.restype = wt.BOOL
k32.SetConsoleScreenBufferSize.argtypes = [wt.HANDLE, ctypes.POINTER(COORD)]
k32.SetConsoleScreenBufferSize.restype = wt.BOOL
k32.GetCurrentConsoleFont.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(CFI)]
k32.GetCurrentConsoleFont.restype = wt.BOOL
k32.SetConsoleWindowInfo.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(wt.SMALL_RECT)]
k32.SetConsoleWindowInfo.restype = wt.BOOL
k32.WriteConsoleW.argtypes = [wt.HANDLE, wt.LPCWSTR, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.WriteConsoleW.restype = wt.BOOL
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.GetConsoleWindow.restype = wt.HWND

TITLE = "SPIKE-P4"
REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe4_report.txt")
f = open(REPORT, "w", encoding="utf-8")


def out(*parts, flush=True):
    f.write(" ".join(str(p) for p in parts) + "\n")
    f.flush()


def csbi(h):
    info = CSBI()
    ok = k32.GetConsoleScreenBufferInfo(h, ctypes.byref(info))
    return ok, info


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
    out(f"child: pid={os.getpid()} argv={sys.argv}")

    h_out = k32.GetStdHandle(-10)
    h_in = k32.GetStdHandle(-11)
    h_err = k32.GetStdHandle(-12)
    out(f"child: GetStdHandle out=0x{(h_out or 0):X} in=0x{(h_in or 0):X} err=0x{(h_err or 0):X}")
    out(f"child: sys.stdout={sys.stdout!r} isatty={getattr(sys.stdout, 'isatty', lambda: '?')()}")

    out(f"child: SetConsoleTitleW -> {k32.SetConsoleTitleW(TITLE)}")
    hwnd = 0
    for _ in range(50):
        hwnd = u32.FindWindowW(None, TITLE)
        if hwnd:
            break
        time.sleep(0.1)
    hwnd_cw = k32.GetConsoleWindow()
    out(f"child: FindWindowW -> {hwnd}; GetConsoleWindow -> {hwnd_cw}")
    if not hwnd:
        return

    # --- can we open CONOUT$ directly? ---
    INVALID = ctypes.c_void_p(-1).value
    hcon = k32.CreateFileW("CONOUT$", 0xC0000000, 7, None, 3, 0, None)
    out(f"child: CreateFileW(CONOUT$) -> 0x{(hcon or 0):X} err={k32.GetLastError()} (invalid=0x{INVALID:X})")

    use_h = hcon if (hcon and hcon != INVALID) else h_out
    if not use_h:
        out("child: no usable handle; aborting")
        return

    ok, i0 = csbi(use_h)
    out(f"child: csbi ok={ok} via handle 0x{use_h:X}: buffer={i0.dwSize.X}x{i0.dwSize.Y} "
        f"viewport={(i0.srWindow.Right - i0.srWindow.Left + 1)}x{(i0.srWindow.Bottom - i0.srWindow.Top + 1)} "
        f"cursor=({i0.dwCursorPosition.X},{i0.dwCursorPosition.Y}) maxwin={i0.dwMaximumWindowSize.X}x{i0.dwMaximumWindowSize.Y}")
    cfi = CFI()
    okf = k32.GetCurrentConsoleFont(use_h, False, ctypes.byref(cfi))
    out(f"child: GetCurrentConsoleFont ok={okf} nFont={cfi.nFont} dwFontSize={cfi.dwFontSize.X}x{cfi.dwFontSize.Y}")

    r0, c0 = rect(hwnd), client(hwnd)
    fb0, hr0 = frame_bounds(hwnd)
    out(f"child: pre-strip rect={r0.right - r0.left}x{r0.bottom - r0.top} client={c0.right - c0.left}x{c0.bottom - c0.top} "
        f"framebounds={fb0.left},{fb0.top} {fb0.right - fb0.left}x{fb0.bottom - fb0.top} hr=0x{hr0:08X} dpi={u32.GetDpiForWindow(hwnd)}")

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
        f"client={c1.right - c1.left}x{c1.bottom - c1.top} "
        f"framebounds gap L={fb1.left - r1.left} T={fb1.top - r1.top} R={r1.right - fb1.right} B={r1.bottom - fb1.bottom}")

    # --- resize tracking: does viewport/buffer follow window size? ---
    for (w, h) in [(500, 400), (300, 250), (700, 300), (600, 480)]:
        u32.SetWindowPos(hwnd, 0, 30, 30, w, h, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(0.25)
        ok, i = csbi(use_h)
        rr, cc = rect(hwnd), client(hwnd)
        out(f"child: req {w}x{h} -> rect {rr.right - rr.left}x{rr.bottom - rr.top} client {cc.right - cc.left}x{cc.bottom - cc.top} "
            f"viewport {(i.srWindow.Right - i.srWindow.Left + 1)}x{(i.srWindow.Bottom - i.srWindow.Top + 1)} buffer {i.dwSize.X}x{i.dwSize.Y} csb_ok={ok}")

    # --- buffer size behavior ---
    e1 = k32.SetConsoleScreenBufferSize(use_h, ctypes.byref(COORD(10, 10)))
    out(f"child: SetBufferSize(10,10) -> {e1} err={k32.GetLastError()}")
    e2 = k32.SetConsoleScreenBufferSize(use_h, ctypes.byref(COORD(150, 150)))
    out(f"child: SetBufferSize(150,150) -> {e2} err={k32.GetLastError()}")
    ok, i = csbi(use_h)
    out(f"child: now buffer={i.dwSize.X}x{i.dwSize.Y} viewport={(i.srWindow.Right - i.srWindow.Left + 1)}x{(i.srWindow.Bottom - i.srWindow.Top + 1)}")

    # --- viewport set ---
    e3 = k32.SetConsoleWindowInfo(use_h, True, ctypes.byref(wt.SMALL_RECT(0, 0, i.dwSize.X - 1, i.dwSize.Y - 1)))
    out(f"child: SetConsoleWindowInfo(full) -> {e3} err={k32.GetLastError()}")

    # --- write to the window ---
    msg = "HELLO FROM CHILD - if you see this, rendering works\r\n"
    written = wt.DWORD()
    okw = k32.WriteConsoleW(use_h, msg, len(msg), ctypes.byref(written), None)
    out(f"child: WriteConsoleW -> {okw} written={written.value} err={k32.GetLastError()}")

    # --- min size scan ---
    out("child: min-size scan (req w -> actual w, then h):")
    for w in [400, 200, 100, 60, 40, 24, 16, 10]:
        u32.SetWindowPos(hwnd, 0, 30, 30, w, 300, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(0.1)
        rr = rect(hwnd)
        out(f"  w={w} -> {rr.right - rr.left}")
    for h in [300, 200, 100, 60, 40, 24, 16, 10]:
        u32.SetWindowPos(hwnd, 0, 30, 30, 300, h, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(0.1)
        rr = rect(hwnd)
        out(f"  h={h} -> {rr.bottom - rr.top}")

    out("child: done, idling")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        out(traceback.format_exc())
    finally:
        f.flush()
    time.sleep(120)