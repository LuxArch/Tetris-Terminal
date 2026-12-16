"""Probe 7 child: nail the exact 'no scrollbar + exact cols x rows' recipe. Short-lived."""
import ctypes
import ctypes.wintypes as wt
import os
import time
import traceback

u32 = ctypes.windll.user32
k32 = ctypes.WinDLL("kernel32", use_last_error=True)

u32.ShowScrollBar.argtypes = [wt.HWND, ctypes.c_int, wt.BOOL]
u32.ShowScrollBar.restype = wt.BOOL


class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]


class CSBI(ctypes.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                ("wAttributes", wt.WORD), ("srWindow", wt.SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]


k32.GetConsoleScreenBufferInfo.argtypes = [wt.HANDLE, ctypes.POINTER(CSBI)]
k32.GetConsoleScreenBufferInfo.restype = wt.BOOL
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE

TITLE = "SPIKE-P7"
REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe7_report.txt")
f = open(REPORT, "w", encoding="utf-8")


def out(*parts):
    f.write(" ".join(str(p) for p in parts) + "\n")
    f.flush()


def csbi(h):
    info = CSBI()
    k32.GetConsoleScreenBufferInfo(h, ctypes.byref(info))
    return info


def rect(hw):
    r = wt.RECT()
    u32.GetWindowRect(hw, ctypes.byref(r))
    return r


def client(hw):
    r = wt.RECT()
    u32.GetClientRect(hw, ctypes.byref(r))
    return r


def state(hwnd, h_con, label):
    rr, cc = rect(hwnd), client(hwnd)
    i = csbi(h_con)
    vc = i.srWindow.Right - i.srWindow.Left + 1
    vr = i.srWindow.Bottom - i.srWindow.Top + 1
    g = (rr.right - rr.left) - (cc.right - cc.left)
    out(f"  [{label}] rect={rr.right - rr.left}x{rr.bottom - rr.top} client={cc.right - cc.left}x{cc.bottom - cc.top} gutter={g} viewport={vc}x{vr}")


def main():
    out(f"child: pid={os.getpid()}")
    out(f"child: SetConsoleTitleW -> {k32.SetConsoleTitleW(TITLE)}")
    hwnd = 0
    for _ in range(50):
        hwnd = u32.FindWindowW(None, TITLE)
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        return
    h_con = k32.CreateFileW("CONOUT$", 0xC0000000, 7, None, 3, 0, None)

    style = u32.GetWindowLongW(hwnd, -16)
    u32.SetWindowLongW(hwnd, -16, style & ~0x00C00000 & ~0x00040000 & ~0x00080000 & ~0x00020000 & ~0x00010000)
    u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020 | 0x0010)
    time.sleep(0.3)

    cols, rows = 30, 12
    W, H = cols * 8, rows * 16  # exact grid pixels, NO +17
    out(f"child: target grid {cols}x{rows} -> window {W}x{H}")

    # Recipe A: size first, then hide scrollbar
    out("child: Recipe A (size -> hide)")
    u32.SetWindowPos(hwnd, 0, 60, 60, W, H, 0x0004 | 0x0010)
    time.sleep(0.25)
    state(hwnd, h_con, "A sized, scrollbar default")
    u32.ShowScrollBar(hwnd, 1, False)
    time.sleep(0.2)
    state(hwnd, h_con, "A hidden")
    # resize again after hiding, then re-hide if needed
    u32.SetWindowPos(hwnd, 0, 60, 60, W, H, 0x0004 | 0x0010)
    time.sleep(0.25)
    state(hwnd, h_con, "A re-sized")
    u32.ShowScrollBar(hwnd, 1, False)
    time.sleep(0.2)
    state(hwnd, h_con, "A re-hidden")

    # Recipe B: hide first, then size
    out("child: Recipe B (hide -> size)")
    u32.ShowScrollBar(hwnd, 1, False)
    u32.SetWindowPos(hwnd, 0, 80, 80, W, H, 0x0004 | 0x0010)
    time.sleep(0.25)
    state(hwnd, h_con, "B hidden+sized")

    # Recipe C: size to W, hide, then verify scroll does not bring it back
    out("child: Recipe C (stability - move window, re-check)")
    u32.SetWindowPos(hwnd, 0, 100, 100, 0, 0, 0x0001 | 0x0004 | 0x0010)  # move only
    time.sleep(0.2)
    state(hwnd, h_con, "C moved")

    out("child: done")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        out(traceback.format_exc())
    finally:
        f.flush()
    time.sleep(4)  # keep window briefly, then exit (no lingering)