"""Probe 6 child: find a way to remove the vertical scrollbar / 17px gutter. Via conhost.exe."""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time
import traceback

u32 = ctypes.windll.user32
k32 = ctypes.WinDLL("kernel32", use_last_error=True)

u32.ShowScrollBar.argtypes = [wt.HWND, ctypes.c_int, wt.BOOL]
u32.ShowScrollBar.restype = wt.BOOL
k32.GetConsoleWindow.restype = wt.HWND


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

TITLE = "SPIKE-P6"
REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe6_report.txt")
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


def gutter_state(hwnd, h_con, label):
    rr, cc = rect(hwnd), client(hwnd)
    i = csbi(h_con)
    vc = i.srWindow.Right - i.srWindow.Left + 1
    vr = i.srWindow.Bottom - i.srWindow.Top + 1
    g = (rr.right - rr.left) - (cc.right - cc.left)
    out(f"  [{label}] rect={rr.right - rr.left}x{rr.bottom - rr.top} client={cc.right - cc.left}x{cc.bottom - cc.top} gutter={g} viewport={vc}x{vr}")
    return g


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

    # strip frame first
    style = u32.GetWindowLongW(hwnd, -16)
    u32.SetWindowLongW(hwnd, -16, style & ~0x00C00000 & ~0x00040000 & ~0x00080000 & ~0x00020000 & ~0x00010000)
    u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020 | 0x0010)
    time.sleep(0.3)

    # target grid
    cols, rows = 30, 12
    W, H = cols * 8 + 17, rows * 16
    u32.SetWindowPos(hwnd, 0, 60, 60, W, H, 0x0004 | 0x0010)
    time.sleep(0.25)
    gutter_state(hwnd, h_con, "baseline")

    # Method 1: ShowScrollBar SB_VERT off
    out("child: Method 1 - ShowScrollBar(SB_VERT, FALSE)")
    r1 = u32.ShowScrollBar(hwnd, 1, False)  # SB_VERT=1
    time.sleep(0.2)
    gutter_state(hwnd, h_con, f"ShowScrollBar ret={r1}")

    # Method 2: remove WS_VSCROLL / WS_HSCROLL style bits
    out("child: Method 2 - strip WS_VSCROLL/WS_HSCROLL + FRAMECHANGED")
    style = u32.GetWindowLongW(hwnd, -16)
    u32.SetWindowLongW(hwnd, -16, style & ~0x00200000 & ~0x00100000)
    u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020 | 0x0010)
    time.sleep(0.25)
    gutter_state(hwnd, h_con, "strip-scroll-style")
    r2 = u32.ShowScrollBar(hwnd, 1, False)
    time.sleep(0.2)
    gutter_state(hwnd, h_con, f"strip+ShowScrollBar ret={r2}")

    # Method 3: mode con cols/lines (resets buffer height -> may remove scrollback)
    out("child: Method 3 - mode con cols/lines via cmd")
    try:
        cp = subprocess.run(
            ["cmd", "/c", f"mode con: cols={cols} lines={rows}"],
            creationflags=0x08000000,  # CREATE_NO_WINDOW
            capture_output=True, timeout=10,
        )
        out(f"  mode rc={cp.returncode} out={cp.stdout[:80]!r} err={cp.stderr[:80]!r}")
    except Exception as e:
        out(f"  mode failed: {e}")
    time.sleep(0.4)
    gutter_state(hwnd, h_con, "after-mode")
    # re-size after mode and re-check
    u32.SetWindowPos(hwnd, 0, 60, 60, W, H, 0x0004 | 0x0010)
    time.sleep(0.25)
    gutter_state(hwnd, h_con, "after-mode+resize")

    out("child: done")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        out(traceback.format_exc())
    finally:
        f.flush()
    time.sleep(120)