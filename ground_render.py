"""Ground renderer: board + HUD drawn into the REAL terminal via VT.

Consumes game_core.Snapshot only (no Win32 logic here beyond termwin I/O).
Uses the alternate screen buffer, absolute cursor positioning, hidden cursor,
and background-colored spaces (no block glyphs).

Layout: board = 10 cols x N rows of blocks (a block is 2 console cols x 1
console row), ANCHORED TO THE BOTTOM terminal row - the board height follows
the terminal (the master passes the visible row count). HUD sits to the right
of the board.

The ACTIVE piece is NEVER drawn here - it is a borderless window owned by the
master. This renderer draws locked cells + HUD only. On lock, the master draws
the locked cells first and hides the piece window afterwards (no blank flash).
"""
from __future__ import annotations

import termwin as tw
from game_core import SHAPES

BOARD_W = 10          # block columns (2 console cols each)
MIN_COLS = 38         # board (20 cols) + HUD panel
MIN_ROWS = 20         # minimum board rows (board is bottom-anchored)

# 256-color backgrounds per piece; piece_child uses the same indices.
BG = {"I": 51, "O": 220, "T": 201, "S": 46, "Z": 196, "J": 27, "L": 255}
BG_EMPTY = 236
HUD_COL = 22    # 1-based console column where the HUD starts
PAINT_COLS = 36 # cols blanked above the board (board + gap + HUD width)


class GroundRenderer:
    def __init__(self, conout):
        self.h = conout
        tw.enable_vt(self.h)
        self._last = None

    def enter(self):
        tw.write_console(self.h, "\x1b[?1049h\x1b[?25l\x1b[2J")

    def leave(self):
        tw.write_console(self.h, "\x1b[?25h\x1b[?1049l")

    def draw(self, snap, status=None, rows=None):
        """Full-frame redraw of locked cells + HUD only; skipped when nothing
        changed. The active piece is a WINDOW and is never drawn here.
        rows = visible terminal rows; the board is anchored to the bottom."""
        if rows is None:
            rows, _ = tw.console_view(self.h)
        board_rows = len(snap.board)
        board_top = rows - board_rows  # 0-based terminal row of the board top
        state = (tuple(tuple(r) for r in snap.board), rows, snap.hold_kind,
                 snap.score, snap.lines, snap.level, snap.game_over, status)
        if state == self._last:
            return
        self._last = state
        out = ["\x1b[H"]
        # rows above the board: blank (stale pixels from a bigger board)
        for r in range(board_top):
            out.append(f"\x1b[{r + 1};1H\x1b[48;5;{BG_EMPTY}m" + " " * PAINT_COLS)
        for row in range(board_rows):
            trow = board_top + row + 1
            for col in range(BOARD_W):
                letter = snap.board[row][col]
                bg = BG[letter] if letter else BG_EMPTY
                out.append(f"\x1b[{trow};{2 * col + 1}H\x1b[48;5;{bg}m  ")
        self._hud(out, snap, status, board_top + 1)
        out.append("\x1b[0m")
        tw.write_console(self.h, "".join(out))

    def _hud(self, out, snap, status, b1):
        c = HUD_COL
        out.append(f"\x1b[{b1};{c}H\x1b[1;37mHOLD\x1b[0m")
        if snap.hold_kind:
            self._preview(out, snap.hold_kind, c, 2)
            self._preview(out, snap.hold_kind, c, b1 + 1)
        out.append(f"\x1b[{b1 + 5};{c}H\x1b[1;37mSCORE\x1b[0m")
        out.append(f"\x1b[{b1 + 6};{c}H{snap.score}")
        out.append(f"\x1b[{b1 + 8};{c}H\x1b[1;37mLEVEL\x1b[0m")
        out.append(f"\x1b[{b1 + 9};{c}H{snap.level}")
        out.append(f"\x1b[{b1 + 11};{c}H\x1b[1;37mLINES\x1b[0m")
        out.append(f"\x1b[{b1 + 12};{c}H{snap.lines}")
        # status line (always cleared first so a stale message disappears)
        out.append(f"\x1b[{b1 + 14};{c}H\x1b[2;37m{' ' * 24}\x1b[0m")
        if status:
            out.append(f"\x1b[{b1 + 14};{c}H\x1b[1;33m{status}\x1b[0m")

    def _preview(self, out, kind, col, row):
        bg = BG.get(kind, 255)
        for x, y in SHAPES[kind]:
            out.append(f"\x1b[{row + y};{col + 2 * x}H\x1b[48;5;{bg}m  ")

    def draw_markers(self, markers):
        """Solid marker cells for calibration: (col, row, color256, kind)."""
        out = ["\x1b[H"]
        for col, row, idx, _kind in markers:
            out.append(f"\x1b[{row + 1};{2 * col + 1}H\x1b[48;5;{idx}m  ")
        out.append("\x1b[0m")
        tw.write_console(self.h, "".join(out))
        self._last = None  # force a full redraw next frame

    def draw_message(self, text):
        """Standalone message (e.g. 'TERMINAL TOO SMALL'); bypasses cache."""
        tw.write_console(self.h, f"\x1b[H\x1b[2;1H\x1b[1;31m{text}\x1b[0m")
        self._last = None