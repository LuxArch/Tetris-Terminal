"""Step 2 spike child: one borderless console window, exact grid, no scrollbar.

Launched by step2_master.py via `conhost.exe python step2_child.py`.
Owns its own window: strips the frame, sizes it to exactly cols x rows cells,
hides the scrollbar, renders a visible test pattern, measures the three
required numbers, writes a report, then idles so the window stays open.
"""
import ctypes
import ctypes.wintypes as wt
import os
import time
import traceback

u32 = ctypes.windll.user32
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwm = ctypes.WinDLL("dwmapi")

# ---- ctypes plumbing (COORD is NOT in ctypes.wintypes) ----
class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]

class CSBI(ctypes.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                ("wAttributes", wt.WORD), ("srWindow", wt.SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]

# CONSOLE_FONT_INFO_EX: cbSize MUST be first and set before the call.
class FONTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("nFont", wt.DWORD), ("dwSize", COORD),
                ("FontFamily", wt.UINT), ("FontWeight", wt.UINT),
                ("FaceName", ctypes.c_wchar * 32)]

u32.ShowScrollBar.argtypes = [wt.HWND, ctypes.c_int, wt.BOOL]
u32.ShowScrollBar.restype = wt.BOOL
k32.GetConsoleScreenBufferInfo.argtypes = [wt.HANDLE, ctypes.POINTER(CSBI)]
k32.GetConsoleScreenBufferInfo.restype = wt.BOOL
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.GetCurrentConsoleFontEx.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(FONTINFO)]
k32.GetCurrentConsoleFontEx.restype = wt.BOOL
k32.WriteConsoleW.argtypes = [wt.HANDLE, wt.LPCWSTR, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.WriteConsoleW.restype = wt.BOOL
dwm.DwmGetWindowAttribute.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint]
dwm.DwmGetWindowAttribute.restype = ctypes.c_long

TITLE = "STEP2-SPIKE"
REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "step2_child_report.txt")

# Target grid. Cell is 8x16 px at 96 DPI (measured). conhost always reserves a
# 17px scrollbar column, so the window must be cols*8+17 wide to show cols cols.
COLS, ROWS = 20, 14
CELL_W, CELL_H = 8, 16
GUTTER = 17

f = open(REPORT, "w", encoding="utf-8")
def out(*parts):
    f.write(" ".join(str(p) for p in parts) + "\n")
    f.flush()

def rect(hw):
    r = wt.RECT(); u32.GetWindowRect(hw, ctypes.byref(r)); return r

def client(hw):
    r = wt.RECT(); u32.GetClientRect(hw, ctypes.byref(r)); return r

def viewport(h_con):
    info = CSBI()
    k32.GetConsoleScreenBufferInfo(h_con, ctypes.byref(info))
    return info.srWindow.Right - info.srWindow.Left + 1, info.srWindow.Bottom - info.srWindow.Top + 1

def frame_gap(hw):
    r = rect(hw)
    fb = wt.RECT()
    dwm.DwmGetWindowAttribute(hw, 9, ctypes.byref(fb), ctypes.sizeof(fb))  # DWMWA_EXTENDED_FRAME_BOUNDS
    return (fb.left - r.left, fb.top - r.top, r.right - fb.right, r.bottom - fb.bottom)

def cell_size(h_con):
    fi = FONTINFO()
    fi.cbSize = ctypes.sizeof(FONTINFO)
    ok = k32.GetCurrentConsoleFontEx(h_con, False, ctypes.byref(fi))
    return ok, fi.dwSize.X, fi.dwSize.Y, fi.FaceName

def render(h_con, cols, rows):
    os.system("")  # enable VT/ANSI on Windows
    border, ca, cb, reset = "\033[96m", "\033[95m", "\033[94m", "\033[0m"
    parts = ["\033[2J\033[H"]
    for y in range(rows):
        for x in range(cols):
            if x == 0 and y == 0:            c, col = "╔", border
            elif x == cols-1 and y == 0:     c, col = "╗", border
            elif x == 0 and y == rows-1:     c, col = "╚", border
            elif x == cols-1 and y == rows-1: c, col = "╝", border
            elif x == 0 or x == cols-1:      c, col = "║", border
            elif y == 0 or y == rows-1:      c, col = "═", border
            else:                            c = "█"; col = ca if (x+y) % 2 == 0 else cb
            parts.append(col + c)
        parts.append("\n")
    parts.append(reset)
    text = "".join(parts)
    written = wt.DWORD()
    k32.WriteConsoleW(h_con, text, len(text), ctypes.byref(written), None)

def main():
    out(f"CHILD_PID={os.getpid()}")
    out(f"child: SetConsoleTitleW -> {k32.SetConsoleTitleW(TITLE)}")
    hwnd = 0
    for _ in range(60):
        hwnd = u32.FindWindowW(None, TITLE)
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        out("child: FATAL - window not found")
        return
    out(f"child: hwnd={hwnd}")

    h_con = k32.CreateFileW("CONOUT$", 0xC0000000, 7, None, 3, 0, None)
    out(f"child: CONOUT$ handle={h_con:#x}")

    # --- strip the frame -> borderless ---
    style = u32.GetWindowLongW(hwnd, -16)
    u32.SetWindowLongW(hwnd, -16, style & ~0x00C00000 & ~0x00040000 & ~0x00080000 & ~0x00020000 & ~0x00010000)
    u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020 | 0x0010)
    time.sleep(0.3)
    out(f"child: style after strip={u32.GetWindowLongW(hwnd, -16):#010x}")

    # --- measurement 1: character cell size ---
    ok, cw, ch, face = cell_size(h_con)
    out(f"CELL={cw}x{ch}")
    out(f"child: GetCurrentConsoleFontEx ok={ok} cell={cw}x{ch} face={face!r}")

    # --- measurement 3: GetWindowRect vs DWM extended frame bounds ---
    g = frame_gap(hwnd)
    out(f"DWM_GAP={g[0]},{g[1]},{g[2]},{g[3]}")
    out(f"child: frame-bounds gap L={g[0]} T={g[1]} R={g[2]} B={g[3]}")

    # --- measurement 2: minimum window size (scan down) ---
    min_w = min_h = None
    for s in [300, 200, 120, 80, 50, 32, 24, 16, 12, 10, 8, 6, 4]:
        u32.SetWindowPos(hwnd, 0, 0, 0, s, s, 0x0004 | 0x0010)
        time.sleep(0.05)
        r = rect(hwnd)
        if (r.right - r.left) == s and (r.bottom - r.top) == s:
            min_w = min_h = s
        else:
            break
    out(f"MIN_WINDOW={min_w}x{min_h}")
    out(f"child: smallest accepted square window = {min_w}x{min_h}")

    # --- size to exactly COLS x ROWS, hide scrollbar ---
    W = COLS * CELL_W + GUTTER
    H = ROWS * CELL_H
    u32.SetWindowPos(hwnd, 0, 120, 120, W, H, 0x0004 | 0x0010)
    time.sleep(0.2)
    u32.ShowScrollBar(hwnd, 1, False)  # SB_VERT
    time.sleep(0.15)
    vc, vr = viewport(h_con)
    rr, cc = rect(hwnd), client(hwnd)
    out(f"child: target {COLS}x{ROWS} -> rect={rr.right-rr.left}x{rr.bottom-rr.top} client={cc.right-cc.left}x{cc.bottom-cc.top} viewport={vc}x{vr}")
    out(f"EXACT={1 if (vc == COLS and vr == ROWS) else 0}")

    # --- render a visible test pattern (border + checkerboard) ---
    render(h_con, COLS, ROWS)

    out("READY")
    out("child: idle (window stays open); master drives movement")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        out(traceback.format_exc())
        f.flush()
    # idle so the window persists for testing
    while True:
        time.sleep(1)