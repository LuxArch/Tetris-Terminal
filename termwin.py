"""Win32 helpers for the terminal-ground design (step 3.5).

Call set_dpi_awareness() once at startup BEFORE any window/console work, so
all coordinates are physical pixels and GDI capture is not virtualized.

Ground = the real Windows Terminal running game.py, located via
GetAncestor(GetConsoleWindow(), GA_ROOTOWNER) (per microsoft/terminal PR
13118). Pieces = borderless conhost windows (verified working in steps 2-3).
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)
gdi = ctypes.WinDLL("gdi32", use_last_error=True)
shcore = ctypes.WinDLL("shcore", use_last_error=True)

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3

GA_ROOTOWNER = 3
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0

# ---- console window styles / window-pos flags --------------------------
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SW_SHOW = 5
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
HWND_TOPMOST = wt.HWND(-1)   # (HWND)-1: always-on-top z-order position
SB_VERT = 1
GWL_STYLE = -16
GWL_EXSTYLE = -20

WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_LAYERED = 0x00080000

# ---- structs (must be defined before prototypes that reference them) ---
class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]


class SMALL_RECT(ctypes.Structure):
    _fields_ = [("L", wt.SHORT), ("T", wt.SHORT),
                ("R", wt.SHORT), ("B", wt.SHORT)]


class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
    _fields_ = [("dwSize", COORD),
                ("dwCursorPosition", COORD),
                ("wAttributes", wt.WORD),
                ("srWindow", SMALL_RECT),
                ("dwMaximumWindowSize", COORD)]


class CONSOLE_CURSOR_INFO(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("bVisible", wt.BOOL)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD),
                ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG),
                ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD),
                ("lpReserved", wt.LPWSTR),
                ("lpDesktop", wt.LPWSTR),
                ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD),
                ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD),
                ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD),
                ("wShowWindow", wt.WORD),
                ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", wt.HANDLE),
                ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE),
                ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]


# ---- prototypes --------------------------------------------------------
k32.GetConsoleWindow.restype = wt.HWND
u32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
u32.GetAncestor.restype = wt.HWND
u32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
u32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
u32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
u32.FindWindowW.restype = wt.HWND
u32.GetForegroundWindow.restype = wt.HWND
u32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
u32.ClientToScreen.restype = wt.BOOL
u32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u32.GetClientRect.restype = wt.BOOL
u32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u32.GetWindowRect.restype = wt.BOOL
u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wt.UINT]
u32.SetWindowPos.restype = wt.BOOL
u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
u32.ShowWindow.restype = wt.BOOL
u32.IsWindowVisible.argtypes = [wt.HWND]
u32.IsWindowVisible.restype = wt.BOOL
u32.ShowScrollBar.argtypes = [wt.HWND, ctypes.c_int, wt.BOOL]
u32.ShowScrollBar.restype = wt.BOOL
u32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
u32.GetWindowLongW.restype = ctypes.c_long
u32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
u32.SetWindowLongW.restype = ctypes.c_long
u32.SetWindowRgn.argtypes = [wt.HWND, wt.HGDIOBJ, wt.BOOL]
u32.SetWindowRgn.restype = wt.HWND
u32.GetSystemMetrics.restype = ctypes.c_int
u32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
u32.MonitorFromWindow.restype = wt.HMONITOR
u32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(MONITORINFO)]
u32.GetMonitorInfoW.restype = wt.BOOL
u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
u32.GetAsyncKeyState.restype = ctypes.c_short
u32.GetDC.argtypes = [wt.HWND]
u32.GetDC.restype = wt.HDC
u32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
u32.ReleaseDC.restype = ctypes.c_int
u32.SetProcessDPIAware.restype = wt.BOOL
u32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
u32.SetProcessDpiAwarenessContext.restype = wt.BOOL

gdi.CreateCompatibleDC.argtypes = [wt.HDC]
gdi.CreateCompatibleDC.restype = wt.HDC
gdi.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi.CreateCompatibleBitmap.restype = wt.HGDIOBJ
gdi.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi.SelectObject.restype = wt.HGDIOBJ
gdi.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi.DeleteObject.restype = wt.BOOL
gdi.DeleteDC.argtypes = [wt.HDC]
gdi.DeleteDC.restype = wt.BOOL
gdi.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                       ctypes.c_int, wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi.BitBlt.restype = wt.BOOL
gdi.GetDIBits.argtypes = [wt.HDC, wt.HGDIOBJ, ctypes.c_uint, ctypes.c_uint,
                          ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
gdi.GetDIBits.restype = ctypes.c_int
gdi.CreateRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
gdi.CreateRectRgn.restype = wt.HGDIOBJ
gdi.CombineRgn.argtypes = [wt.HGDIOBJ, wt.HGDIOBJ, wt.HGDIOBJ, ctypes.c_int]
gdi.CombineRgn.restype = ctypes.c_int

shcore.GetDpiForMonitor.argtypes = [wt.HMONITOR, ctypes.c_int,
                                    ctypes.POINTER(wt.UINT),
                                    ctypes.POINTER(wt.UINT)]
shcore.GetDpiForMonitor.restype = ctypes.c_long

k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p,
                            wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.WriteConsoleW.argtypes = [wt.HANDLE, wt.LPCWSTR, wt.DWORD,
                              ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.WriteConsoleW.restype = wt.BOOL
k32.GetConsoleScreenBufferInfo.argtypes = [wt.HANDLE,
                                           ctypes.POINTER(CONSOLE_SCREEN_BUFFER_INFO)]
k32.GetConsoleScreenBufferInfo.restype = wt.BOOL
k32.SetConsoleScreenBufferSize.argtypes = [wt.HANDLE, COORD]
k32.SetConsoleScreenBufferSize.restype = wt.BOOL
k32.SetConsoleWindowInfo.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(COORD)]
k32.SetConsoleWindowInfo.restype = wt.BOOL
k32.GetConsoleMode.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
k32.GetConsoleMode.restype = wt.BOOL
k32.SetConsoleMode.argtypes = [wt.HANDLE, wt.DWORD]
k32.SetConsoleMode.restype = wt.BOOL
k32.SetConsoleCursorInfo.argtypes = [wt.HANDLE,
                                    ctypes.POINTER(CONSOLE_CURSOR_INFO)]
k32.SetConsoleCursorInfo.restype = wt.BOOL
k32.SetConsoleTitleW.argtypes = [wt.LPCWSTR]
k32.SetConsoleTitleW.restype = wt.BOOL
k32.CreateProcessW.restype = wt.BOOL
k32.CreateProcessW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.c_void_p,
                              ctypes.c_void_p, wt.BOOL, wt.DWORD,
                              ctypes.c_void_p, wt.LPCWSTR,
                              ctypes.POINTER(STARTUPINFOW),
                              ctypes.POINTER(PROCESS_INFORMATION)]
k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
k32.WaitForSingleObject.restype = wt.DWORD
k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
k32.TerminateProcess.restype = wt.BOOL
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.CloseHandle.restype = wt.BOOL


# ---- helpers -----------------------------------------------------------
def set_dpi_awareness() -> str:
    """PER_MONITOR_AWARE_V2 preferred; falls back to system DPI awareness."""
    try:
        if u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except Exception:
        pass
    u32.SetProcessDPIAware()
    return "system"


def open_conout() -> int:
    """Open CONOUT$ for console I/O (verified pattern from step 2)."""
    h = k32.CreateFileW("CONOUT$", GENERIC_READ | GENERIC_WRITE,
                        FILE_SHARE_READ | FILE_SHARE_WRITE, None,
                        OPEN_EXISTING, 0, None)
    if not h or h == -1:
        raise ctypes.WinError(ctypes.get_last_error())
    return h


def write_console(h, text):
    written = wt.DWORD()
    if not k32.WriteConsoleW(wt.HANDLE(h), text, len(text),
                             ctypes.byref(written), None):
        raise ctypes.WinError(ctypes.get_last_error())


def console_size(h):
    """(cols, rows) of the console BUFFER (may exceed the visible window)."""
    info = CONSOLE_SCREEN_BUFFER_INFO()
    if not k32.GetConsoleScreenBufferInfo(wt.HANDLE(h), ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    return info.dwSize.X, info.dwSize.Y


def console_view(h):
    """(cols, rows) currently VISIBLE in the window (srWindow)."""
    info = CONSOLE_SCREEN_BUFFER_INFO()
    if not k32.GetConsoleScreenBufferInfo(wt.HANDLE(h), ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    s = info.srWindow
    return s.R - s.L + 1, s.B - s.T + 1


def enable_vt(h):
    mode = wt.DWORD()
    if k32.GetConsoleMode(wt.HANDLE(h), ctypes.byref(mode)):
        k32.SetConsoleMode(wt.HANDLE(h), mode.value | 0x0004)


def window_class(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(wt.HWND(hwnd), buf, 256)
    return buf.value


def window_title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(wt.HWND(hwnd), buf, 512)
    return buf.value


def find_terminal_hwnd():
    """(hwnd, how). GA_ROOTOWNER chain per microsoft/terminal PR 13118."""
    console = k32.GetConsoleWindow()
    if not console:
        raise RuntimeError("GetConsoleWindow() returned NULL - no console?")
    root_owner = u32.GetAncestor(wt.HWND(console), GA_ROOTOWNER)
    if root_owner:
        return root_owner, "GetAncestor(GetConsoleWindow(), GA_ROOTOWNER)"
    return console, "GetConsoleWindow() (GA_ROOTOWNER was NULL)"


def client_origin(hwnd):
    p = wt.POINT(0, 0)
    u32.ClientToScreen(wt.HWND(hwnd), ctypes.byref(p))
    return p.x, p.y


def client_size(hwnd):
    r = wt.RECT()
    u32.GetClientRect(wt.HWND(hwnd), ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


def window_rect(hwnd):
    r = wt.RECT()
    u32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def foreground_hwnd():
    return u32.GetForegroundWindow()


def monitor_of(hwnd):
    return u32.MonitorFromWindow(wt.HWND(hwnd), 2)  # MONITOR_DEFAULTTONEAREST


def monitor_workarea(monitor):
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not u32.GetMonitorInfoW(monitor, ctypes.byref(mi)):
        raise ctypes.WinError(ctypes.get_last_error())
    return (mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom)


def monitor_dpi(monitor):
    x, y = wt.UINT(), wt.UINT()
    hr = shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(x), ctypes.byref(y))
    if hr != 0:
        return None
    return x.value, y.value


def virtual_screen():
    return (u32.GetSystemMetrics(76), u32.GetSystemMetrics(77),
            u32.GetSystemMetrics(78), u32.GetSystemMetrics(79))


def capture_screen(x, y, w, h):
    """Grab a screen rect (physical px). Returns top-down 32bpp bytes."""
    hdc = u32.GetDC(None)
    mem = gdi.CreateCompatibleDC(hdc)
    bmp = gdi.CreateCompatibleBitmap(hdc, w, h)
    old = gdi.SelectObject(mem, bmp)
    ok = gdi.BitBlt(mem, 0, 0, w, h, hdc, x, y, SRCCOPY)
    buf = None
    if ok:
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # top-down
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
    gdi.SelectObject(mem, old)
    gdi.DeleteObject(bmp)
    gdi.DeleteDC(mem)
    u32.ReleaseDC(None, hdc)
    if not ok or buf is None:
        raise ctypes.WinError(ctypes.get_last_error())
    return buf.raw