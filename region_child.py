"""Region-clip probe child.

Reads the console cell size at runtime, then tests SetWindowRgn on its own
borderless console window:
  1. clip off the 17px scrollbar strip (rectangular region)
  2. clip to an L-tetromino outline built from 16x16 px blocks (2 cols x 1 row)
  3. verify with PtInRegion, then move + repaint and re-check survival.
Writes everything to region_report.txt, then idles so the window stays visible.
"""
import ctypes
import ctypes.wintypes as wt
import os
import time
import traceback

u32 = ctypes.windll.user32
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi = ctypes.WinDLL("gdi32", use_last_error=True)

class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]

class CSBI(ctypes.Structure):
    _fields_ = [("dwSize", COORD), ("dwCursorPosition", COORD),
                ("wAttributes", wt.WORD), ("srWindow", wt.SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]

class FONTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("nFont", wt.DWORD), ("dwSize", COORD),
                ("FontFamily", wt.UINT), ("FontWeight", wt.UINT),
                ("FaceName", ctypes.c_wchar * 32)]

gdi.CreateRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
gdi.CreateRectRgn.restype = wt.HANDLE
gdi.CombineRgn.argtypes = [wt.HANDLE, wt.HANDLE, wt.HANDLE, ctypes.c_int]
gdi.CombineRgn.restype = ctypes.c_int
u32.SetWindowRgn.argtypes = [wt.HWND, wt.HANDLE, wt.BOOL]
u32.SetWindowRgn.restype = ctypes.c_int
u32.GetWindowRgn.argtypes = [wt.HWND, wt.HANDLE]
u32.GetWindowRgn.restype = ctypes.c_int
gdi.PtInRegion.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_int]
gdi.PtInRegion.restype = wt.BOOL
gdi.GetRgnBox.argtypes = [wt.HANDLE, ctypes.POINTER(wt.RECT)]
gdi.GetRgnBox.restype = ctypes.c_int
gdi.DeleteObject.argtypes = [wt.HANDLE]
gdi.DeleteObject.restype = wt.BOOL
u32.InvalidateRect.argtypes = [wt.HWND, ctypes.c_void_p, wt.BOOL]
u32.InvalidateRect.restype = wt.BOOL
k32.GetConsoleScreenBufferInfo.argtypes = [wt.HANDLE, ctypes.POINTER(CSBI)]
k32.GetConsoleScreenBufferInfo.restype = wt.BOOL
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.GetCurrentConsoleFontEx.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(FONTINFO)]
k32.GetCurrentConsoleFontEx.restype = wt.BOOL
k32.WriteConsoleW.argtypes = [wt.HANDLE, wt.LPCWSTR, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.WriteConsoleW.restype = wt.BOOL

RGN_AND, RGN_OR = 1, 2
TITLE = "REGION-PROBE"
REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "region_report.txt")

f = open(REPORT, "w", encoding="utf-8")
def out(*p):
    f.write(" ".join(str(x) for x in p) + "\n"); f.flush()

def rect(hw):
    r = wt.RECT(); u32.GetWindowRect(hw, ctypes.byref(r)); return r

def client(hw):
    r = wt.RECT(); u32.GetClientRect(hw, ctypes.byref(r)); return r

def viewport(h):
    i = CSBI(); k32.GetConsoleScreenBufferInfo(h, ctypes.byref(i))
    return i.srWindow.Right - i.srWindow.Left + 1, i.srWindow.Bottom - i.srWindow.Top + 1

def cell(h):
    fi = FONTINFO(); fi.cbSize = ctypes.sizeof(FONTINFO)
    ok = k32.GetCurrentConsoleFontEx(h, False, ctypes.byref(fi))
    return ok, fi.dwSize.X, fi.dwSize.Y

def probe_region(name, hw, pts):
    """Copy the window's current region and test points + bounding box."""
    rgn = gdi.CreateRectRgn(0, 0, 0, 0)
    n = u32.GetWindowRgn(hw, rgn)
    box = wt.RECT()
    gdi.GetRgnBox(rgn, ctypes.byref(box))
    inside = [(p, bool(gdi.PtInRegion(rgn, p[0], p[1]))) for p in pts]
    out(f"[{name}] GetWindowRgn_ret={n} box=({box.left},{box.top})-({box.right},{box.bottom}) "
        f"size={box.right-box.left}x{box.bottom-box.top}")
    for p, ins in inside:
        out(f"[{name}]   PtInRegion{p} -> {ins}")
    gdi.DeleteObject(rgn)
    return inside

def main():
    out(f"CHILD_PID={os.getpid()}")
    out(f"SetConsoleTitleW -> {k32.SetConsoleTitleW(TITLE)}")
    hwnd = 0
    for _ in range(60):
        hwnd = u32.FindWindowW(None, TITLE)
        if hwnd: break
        time.sleep(0.1)
    if not hwnd:
        out("FATAL window not found"); return
    out(f"hwnd={hwnd}")

    h = k32.CreateFileW("CONOUT$", 0xC0000000, 7, None, 3, 0, None)

    # borderless
    style = u32.GetWindowLongW(hwnd, -16)
    u32.SetWindowLongW(hwnd, -16, style & ~0x00C00000 & ~0x00040000 & ~0x00080000 & ~0x00020000 & ~0x00010000)
    u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001|0x0002|0x0004|0x0020|0x0010)
    time.sleep(0.3)

    # ---- read cell size at runtime ----
    ok, cw, chh = cell(h)
    out(f"CELL_READ ok={ok} cell={cw}x{chh}")
    # block = 2 cols x 1 row  -> 16x16 px for an 8x16 cell
    bw, bh = 2 * cw, chh
    out(f"BLOCK={bw}x{bh} (2 cols x 1 row)")

    # size window generously so the L fits; hide scrollbar
    COLS, ROWS = 12, 8
    u32.SetWindowPos(hwnd, 0, 150, 150, COLS*cw + 17, ROWS*chh, 0x0004|0x0010)
    time.sleep(0.2)
    u32.ShowScrollBar(hwnd, 1, False)
    time.sleep(0.15)
    rr, cc = rect(hwnd), client(hwnd)
    rw, rh = rr.right-rr.left, rr.bottom-rr.top
    vc, vr = viewport(h)
    out(f"window rect={rw}x{rh} client={cc.right-cc.left}x{cc.bottom-cc.top} viewport={vc}x{vr}")

    text_w = vc * cw  # width actually used by text columns
    out(f"text_w={text_w} margin={rw - text_w}")

    # ---- Part 1: clip off the scrollbar strip (rectangular) ----
    strip = gdi.CreateRectRgn(0, 0, text_w, rh)
    u32.SetWindowRgn(hwnd, strip, True)
    time.sleep(0.2)
    # points: inside text area, and inside the would-be margin
    probe_region("clip-strip", hwnd, [(text_w//2, rh//2), (rw - 5, rh//2)])
    gdi.DeleteObject(strip)

    # ---- Part 2: clip to L-tetromino of 16x16 blocks ----
    # L made of blocks: (0,0),(0,1),(0,2),(1,2)  in block coords
    blocks = [(0,0), (0,1), (0,2), (1,2)]
    lrgn = gdi.CreateRectRgn(0, 0, 0, 0)
    for (bx, by) in blocks:
        r = gdi.CreateRectRgn(bx*bw, by*bh, (bx+1)*bw, (by+1)*bh)
        gdi.CombineRgn(lrgn, lrgn, r, RGN_OR)
        gdi.DeleteObject(r)
    u32.SetWindowRgn(hwnd, lrgn, True)
    time.sleep(0.2)
    # probe points: center of each block (should be IN) + the notch (should be OUT)
    pts = [(bx*bw + bw//2, by*bh + bh//2) for (bx, by) in blocks]
    pts.append((1*bw + bw//2, 0*bh + bh//2))  # top-right notch -> expect OUT
    probe_region("clip-L", hwnd, pts)
    out(f"L_bbox_expect={2*bw}x{3*bh}")

    # ---- survival: move + repaint, then re-check ----
    r0 = rect(hwnd)
    u32.SetWindowPos(hwnd, 0, r0.left + 100, r0.top + 60, 0, 0, 0x0001|0x0004|0x0010)
    time.sleep(0.25)
    u32.InvalidateRect(hwnd, None, True)
    # force a console repaint too
    msg = "repaint\n"
    w = wt.DWORD()
    k32.WriteConsoleW(h, msg, len(msg), ctypes.byref(w), None)
    time.sleep(0.3)
    r1 = rect(hwnd)
    out(f"moved: ({r0.left},{r0.top}) -> ({r1.left},{r1.top})")
    probe_region("after-move+repaint", hwnd, pts)

    out("READY")
    out("child idle; window shows the clipped L. master may move it.")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        out(traceback.format_exc()); f.flush()
    while True:
        time.sleep(1)