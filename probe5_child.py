"""Probe 5 child: resolve the scrollbar / buffer-size mechanics. Launched via conhost.exe."""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import time
import traceback

u32 = ctypes.windll.user32
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwm = ctypes.WinDLL("dwmapi")


class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]


class CSBI(ctypes.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                ("wAttributes", wt.WORD), ("srWindow", wt.SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]


class CFI(ctypes.Structure):
    _fields_ = [("nFont", wt.DWORD), ("dwFontSize", COORD)]


class CFIEx(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("nFont", wt.DWORD), ("dwFontSize", COORD),
                ("FontFamily", wt.UINT), ("FontWeight", wt.UINT),
                ("FaceName", wt.WCHAR * 32)]


k32.GetConsoleScreenBufferInfo.argtypes = [wt.HANDLE, ctypes.POINTER(CSBI)]
k32.GetConsoleScreenBufferInfo.restype = wt.BOOL
k32.SetConsoleScreenBufferSize.argtypes = [wt.HANDLE, ctypes.POINTER(COORD)]
k32.SetConsoleScreenBufferSize.restype = wt.BOOL
k32.GetCurrentConsoleFont.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(CFI)]
k32.GetCurrentConsoleFont.restype = wt.BOOL
k32.SetCurrentConsoleFontEx.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(CFIEx)]
k32.SetCurrentConsoleFontEx.restype = wt.BOOL
k32.SetConsoleWindowInfo.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(wt.SMALL_RECT)]
k32.SetConsoleWindowInfo.restype = wt.BOOL
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.GetConsoleWindow.restype = wt.HWND

TITLE = "SPIKE-P5"
REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe5_report.txt")
f = open(REPORT, "w", encoding="utf-8")


def out(*parts):
    f.write(" ".join(str(p) for p in parts) + "\n")
    f.flush()


def err():
    return k32.GetLastError()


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

    h_std = k32.GetStdHandle(-10)
    h_con = k32.CreateFileW("CONOUT$", 0xC0000000, 7, None, 3, 0, None)
    out(f"child: h_std=0x{h_std:X} h_con=0x{(h_con or 0):X}")

    # strip frame
    style = u32.GetWindowLongW(hwnd, -16)
    u32.SetWindowLongW(hwnd, -16, style & ~0x00C00000 & ~0x00040000 & ~0x00080000 & ~0x00020000 & ~0x00010000)
    u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020 | 0x0010)
    time.sleep(0.3)

    ok, i = csbi(h_con)
    vc = i.srWindow.Right - i.srWindow.Left + 1
    vr = i.srWindow.Bottom - i.srWindow.Top + 1
    out(f"child: start buffer={i.dwSize.X}x{i.dwSize.Y} viewport={vc}x{vr}")

    # --- buffer resize attempts on both handles, various sizes ---
    for hname, h in [("std", h_std), ("con", h_con)]:
        for (bw, bh) in [(vc, vr), (vc, vr + 5), (vc + 10, vr), (i.dwSize.X, vr), (120, 40)]:
            e = k32.SetConsoleScreenBufferSize(h, ctypes.byref(COORD(bw, bh)))
            ok2, i2 = csbi(h)
            rr, cc = rect(hwnd), client(hwnd)
            out(f"  [{hname}] SetBufferSize({bw},{bh}) -> ret={e} err={err()} | now buffer={i2.dwSize.X}x{i2.dwSize.Y} "
                f"rect={rr.right - rr.left}x{rr.bottom - rr.top} client={cc.right - cc.left}x{cc.bottom - cc.top} "
                f"gutter={(rr.right - rr.left) - (cc.right - cc.left)}")

    # --- try to reach the no-scrollbar state: buffer == viewport ---
    ok, i = csbi(h_con)
    vc = i.srWindow.Right - i.srWindow.Left + 1
    vr = i.srWindow.Bottom - i.srWindow.Top + 1
    out(f"child: attempting no-scrollbar: buffer=({vc},{vr})")
    e = k32.SetConsoleScreenBufferSize(h_con, ctypes.byref(COORD(vc, vr)))
    ok2, i2 = csbi(h_con)
    rr, cc = rect(hwnd), client(hwnd)
    out(f"  SetBufferSize({vc},{vr}) -> ret={e} err={err()} | buffer={i2.dwSize.X}x{i2.dwSize.Y} "
        f"gutter={(rr.right - rr.left) - (cc.right - cc.left)}")

    # --- pixel -> grid mapping: set window to exact cols*8 x rows*16 ---
    cols, rows = 30, 12
    out(f"child: sizing window to {cols}*8={cols*8} x {rows}*16={rows*16} (plus gutter if any)")
    for extra in [0, 17]:
        w = cols * 8 + extra
        h = rows * 16
        u32.SetWindowPos(hwnd, 0, 40, 40, w, h, 0x0004 | 0x0010)
        time.sleep(0.25)
        ok3, i3 = csbi(h_con)
        rr, cc = rect(hwnd), client(hwnd)
        out(f"  extra={extra}: rect={rr.right - rr.left}x{rr.bottom - rr.top} "
            f"viewport={(i3.srWindow.Right - i3.srWindow.Left + 1)}x{(i3.srWindow.Bottom - i3.srWindow.Top + 1)} "
            f"client={cc.right - cc.left}x{cc.bottom - cc.top}")

    # --- font control: try setting Consolas ---
    cfi = CFI()
    k32.GetCurrentConsoleFont(h_con, False, ctypes.byref(cfi))
    out(f"child: current font nFont={cfi.nFont} size={cfi.dwFontSize.X}x{cfi.dwFontSize.Y}")
    fex = CFIEx()
    fex.cbSize = ctypes.sizeof(CFIEx)
    fex.FaceName = "Consolas"
    fex.dwFontSize = COORD(16, 24)  # point-ish size; conhost interprets
    r = k32.SetCurrentConsoleFontEx(h_con, False, ctypes.byref(fex))
    out(f"child: SetCurrentConsoleFontEx(Consolas,16x24) -> ret={r} err={err()}")
    cfi2 = CFI()
    k32.GetCurrentConsoleFont(h_con, False, ctypes.byref(cfi2))
    out(f"child: font now nFont={cfi2.nFont} size={cfi2.dwFontSize.X}x{cfi2.dwFontSize.Y}")

    out("child: done")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        out(traceback.format_exc())
    finally:
        f.flush()
    time.sleep(120)