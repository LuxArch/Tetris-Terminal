"""Pixel <-> grid calibration + tetromino region geometry.

Renderer support only - contains NO game logic. The game lives in game_core.py.

Conventions (all read/derived at runtime, nothing hardcoded):
- A console cell is (cell_w, cell_h) pixels, read via GetCurrentConsoleFontEx.
- A tetromino BLOCK is 2 console cols x 1 console row  ->  (2*cell_w, cell_h) px.
- The logical board is in BLOCK units (game_core's 10x20 cells map 1:1 to blocks).
- grid cell (col,row) -> pixel  origin + (col*bw, row*bh).
- Piece windows are a fixed 4x4-block box; rotation swaps the region, never resizes.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt

from game_core import SHAPES, BOX, rotate_cw

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi = ctypes.WinDLL("gdi32", use_last_error=True)


class COORD(ctypes.Structure):
    _fields_ = [("X", wt.SHORT), ("Y", wt.SHORT)]


class CONSOLE_FONT_INFO_EX(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("nFont", wt.DWORD),
        ("dwFontSize", COORD),
        ("FontFamily", wt.DWORD),
        ("FontWeight", wt.DWORD),
        ("FaceName", ctypes.c_wchar * 32),
    ]


# ---- console font (cell size) -------------------------------------------
k32.GetCurrentConsoleFontEx.argtypes = [wt.HANDLE, wt.BOOL,
                                        ctypes.POINTER(CONSOLE_FONT_INFO_EX)]
k32.GetCurrentConsoleFontEx.restype = wt.BOOL


def read_cell(h: int) -> tuple[int, int]:
    """Read the console cell size (w, h) in pixels from a console handle."""
    fi = CONSOLE_FONT_INFO_EX()
    fi.cbSize = ctypes.sizeof(CONSOLE_FONT_INFO_EX)
    if not k32.GetCurrentConsoleFontEx(wt.HANDLE(h), False, ctypes.byref(fi)):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(fi.dwFontSize.X), int(fi.dwFontSize.Y)


def block_px(cell_w: int, cell_h: int) -> tuple[int, int]:
    """Tetromino block size in pixels: 2 cols x 1 row."""
    return 2 * cell_w, cell_h


# ---- grid <-> pixel ------------------------------------------------------
def grid_to_pixel(col: int, row: int, ox: int, oy: int,
                  bw: int, bh: int) -> tuple[int, int]:
    return ox + col * bw, oy + row * bh


def pixel_to_grid(x: int, y: int, ox: int, oy: int,
                  bw: int, bh: int) -> tuple[int, int]:
    return (x - ox) // bw, (y - oy) // bh


# ---- tetromino geometry --------------------------------------------------
def local_cells(kind: str, rot: int) -> list[tuple[int, int]]:
    """Piece cells relative to its bounding-box top-left, for a given rotation."""
    base = SHAPES[kind]
    n = BOX[kind]
    for _ in range(rot % 4):
        base = rotate_cw(base, n)
    return list(base)


# Precompute the 7 pieces x 4 rotations as block-coordinate lists (the region
# data). The HRGN itself is built on demand from these lists - cheap (<=4 rects)
# and avoids any SetWindowRgn region-ownership ambiguity.
PIECE_BLOCKS: dict[str, list[list[tuple[int, int]]]] = {
    k: [local_cells(k, r) for r in range(4)] for k in SHAPES
}

# gdi region functions
RGN_OR = 2
gdi.CreateRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
gdi.CreateRectRgn.restype = wt.HGDIOBJ
gdi.CombineRgn.argtypes = [wt.HGDIOBJ, wt.HGDIOBJ, wt.HGDIOBJ, ctypes.c_int]
gdi.CombineRgn.restype = ctypes.c_int
gdi.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi.DeleteObject.restype = wt.BOOL
gdi.PtInRegion.argtypes = [wt.HGDIOBJ, ctypes.c_int, ctypes.c_int]
gdi.PtInRegion.restype = wt.BOOL


def build_region(cells, bw: int, bh: int) -> int:
    """HRGN = union of one bw x bh rect per block. Caller keeps it alive."""
    rgn = gdi.CreateRectRgn(0, 0, 0, 0)
    for lx, ly in cells:
        r = gdi.CreateRectRgn(lx * bw, ly * bh, (lx + 1) * bw, (ly + 1) * bh)
        gdi.CombineRgn(rgn, rgn, r, RGN_OR)
        gdi.DeleteObject(r)
    return rgn