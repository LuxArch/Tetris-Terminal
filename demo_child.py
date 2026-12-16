"""Console-window renderer child. Hosts ONE console window (role=ground|piece).

Dumb renderer: it never decides game state. It reads the shared state file the
master writes and draws whatever role it owns. Cell size is read at runtime.

Usage:  python demo_child.py <role> <state_file> <report_file> <title>
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback

import ctypes
from ctypes import wintypes as wt

import calibration as cal

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 1
FILE_SHARE_WRITE = 2
OPEN_EXISTING = 3
SB_VERT = 1
SW_HIDE = 0
SW_SHOW = 5
GWL_STYLE = -16
GWL_EXSTYLE = -20
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWNOACTIVATE = 0x0040

# ANSI foreground colors per tetromino letter.
FG = {"I": "96", "O": "93", "T": "95", "S": "92", "Z": "91", "J": "94", "L": "97"}


class RECT(ctypes.Structure):
    _fields_ = [("l", wt.LONG), ("t", wt.LONG), ("r", wt.LONG), ("b", wt.LONG)]


k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p,
                            wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.WriteConsoleW.argtypes = [wt.HANDLE, wt.LPCWSTR, wt.DWORD,
                              ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
k32.WriteConsoleW.restype = wt.BOOL
k32.SetConsoleTitleW.argtypes = [wt.LPCWSTR]
k32.SetConsoleTitleW.restype = wt.BOOL
u32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
u32.FindWindowW.restype = wt.HWND
u32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
u32.GetWindowLongW.restype = ctypes.c_long
u32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
u32.SetWindowLongW.restype = ctypes.c_long
u32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
u32.GetWindowRect.restype = wt.BOOL
u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wt.UINT]
u32.SetWindowPos.restype = wt.BOOL
u32.ShowScrollBar.argtypes = [wt.HWND, ctypes.c_int, wt.BOOL]
u32.ShowScrollBar.restype = wt.BOOL
u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
u32.ShowWindow.restype = wt.BOOL
u32.SetWindowRgn.argtypes = [wt.HWND, wt.HGDIOBJ, wt.BOOL]
u32.SetWindowRgn.restype = wt.HWND


def rect(hw):
    r = RECT()
    u32.GetWindowRect(hw, ctypes.byref(r))
    return r.l, r.t, r.r, r.b


def write_console(h, text):
    written = wt.DWORD()
    k32.WriteConsoleW(h, text, len(text), ctypes.byref(written), None)


def strip_frame(hw):
    style = u32.GetWindowLongW(hw, GWL_STYLE)
    style &= ~0x00C00000 & ~0x00040000 & ~0x00080000 & ~0x00020000 & ~0x00010000
    u32.SetWindowLongW(hw, GWL_STYLE, style)


def find_self(title, timeout=15.0):
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        hw = u32.FindWindowW(None, title)
        if hw:
            return hw
        time.sleep(0.05)
    raise RuntimeError(f"window {title!r} not found")


def render_board(board, h):
    out = ["\x1b[H"]
    for row in range(len(board)):
        for col in range(len(board[0])):
            letter = board[row][col]
            ar, ac = row + 1, 2 * col + 1
            if letter:
                out.append(f"\x1b[{ar};{ac}H\x1b[{FG[letter]}m\u2588\u2588\x1b[0m")
            else:
                out.append(f"\x1b[{ar};{ac}H  ")
    write_console(h, "".join(out))


def render_piece(kind, rot, h, hw, bw, bh):
    cells = cal.PIECE_BLOCKS[kind][rot % 4]
    filled = set(cells)
    out = ["\x1b[H"]
    for ly in range(4):
        for lx in range(4):
            ar, ac = ly + 1, 2 * lx + 1
            if (lx, ly) in filled:
                out.append(f"\x1b[{ar};{ac}H\x1b[{FG[kind]}m\u2588\u2588\x1b[0m")
            else:
                out.append(f"\x1b[{ar};{ac}H  ")
    write_console(h, "".join(out))
    rgn = cal.build_region(cells, bw, bh)
    u32.SetWindowRgn(hw, rgn, True)


def main():
    role, state_path, report_path, title = sys.argv[1:5]
    os.system("")  # enable ANSI in this console
    h = k32.CreateFileW("CONOUT$", GENERIC_READ | GENERIC_WRITE,
                        FILE_SHARE_READ | FILE_SHARE_WRITE, None,
                        OPEN_EXISTING, 0, None)
    if not h:
        raise RuntimeError("CreateFileW CONOUT$ failed")
    k32.SetConsoleTitleW(title)
    hw = find_self(title)
    if role == "piece":
        # Stay invisible until the master has positioned it at the spawn cell,
        # so it never flashes at this placeholder location.
        u32.ShowWindow(hw, SW_HIDE)

    cw, ch = cal.read_cell(int(h))
    bw, bh = cal.block_px(cw, ch)

    strip_frame(hw)
    u32.ShowScrollBar(hw, SB_VERT, False)

    if role == "ground":
        cols, rows = 20, 20
        rect_w, rect_h = cols * cw + 17, rows * ch
        u32.SetWindowPos(hw, None, 120, 120, rect_w, rect_h,
                         SWP_SHOWNOACTIVATE | SWP_NOZORDER)
        rgn = cal.gdi.CreateRectRgn(0, 0, cols * cw, rect_h)
        u32.SetWindowRgn(hw, rgn, True)
    elif role == "piece":
        cols, rows = 8, 4  # 4x4 blocks
        rect_w, rect_h = cols * cw + 17, rows * ch
        u32.SetWindowPos(hw, None, 320, 120, rect_w, rect_h,
                         SWP_SHOWNOACTIVATE | SWP_NOZORDER)
        rgn = cal.gdi.CreateRectRgn(0, 0, cols * cw, rect_h)
        u32.SetWindowRgn(hw, rgn, True)
    else:
        raise ValueError(f"bad role {role!r}")

    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"ROLE={role}\nCELL={cw}x{ch}\nRECT={rect(hw)}\nREADY\n")
        f.flush()

    last_board_seq = -1
    last_shape = None
    while True:
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError):
            time.sleep(0.016)
            continue
        if st.get("quit"):
            break
        if role == "ground":
            bseq = st.get("board_seq", -1)
            if bseq != last_board_seq:
                last_board_seq = bseq
                render_board(st["board"], h)
        else:
            p = st.get("piece")
            if p:
                shape = (p["kind"], p["rot"])
                if shape != last_shape:
                    last_shape = shape
                    render_piece(p["kind"], p["rot"], h, hw, bw, bh)
        time.sleep(0.008)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)