"""Plain-ANSI text renderer (step 1). Consumes game_core.Snapshot only."""
from __future__ import annotations

import os
import sys

from game_core import BOARD_W, BOARD_H, SHAPES, BOX

RESET = "\x1b[0m"
FG = {
    "I": "\x1b[96m", "O": "\x1b[93m", "T": "\x1b[95m", "S": "\x1b[92m",
    "Z": "\x1b[91m", "J": "\x1b[94m", "L": "\x1b[97m",
}
DIM = "\x1b[90m"
RED = "\x1b[91m"
YELLOW = "\x1b[93m"


class TextRenderer:
    def __init__(self):
        os.system("")  # enable VT processing on legacy consoles; no-op on Windows Terminal
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    def draw(self, snap, paused=False):
        grid = [row[:] for row in snap.board]
        for x, y in snap.piece_cells:
            if 0 <= y < BOARD_H:
                grid[y][x] = snap.piece_kind

        board_lines = [DIM + "+" + "-" * (2 * BOARD_W) + "+" + RESET]
        for y in range(BOARD_H):
            cells = "".join(
                (FG[c] + "\u2588\u2588" + RESET) if c
                else (FG[snap.piece_kind] + "[]" + RESET)
                if (x, y) in snap.ghost_cells else "  "
                for x, c in enumerate(grid[y])
            )
            board_lines.append(DIM + "|" + RESET + cells + DIM + "|" + RESET)
        board_lines.append(DIM + "+" + "-" * (2 * BOARD_W) + "+" + RESET)

        panel = self._panel(snap, paused)
        while len(panel) < len(board_lines):
            panel.append("")

        out = ["\x1b[2J\x1b[H", "TETRIS - text renderer (step 1)\n"]
        for bl, pl in zip(board_lines, panel):
            out.append(bl + "   " + pl + "\n")
        print("".join(out), flush=True)

    def _panel(self, snap, paused=False):
        lines = ["NEXT", ""]
        cells = SHAPES[snap.next_kinds[0]]
        xs = [x for x, _ in cells]
        ys = [y for _, y in cells]
        minx, miny = min(xs), min(ys)
        w = max(xs) - minx + 1
        h = max(ys) - miny + 1
        for yy in range(h):
            row = "  "
            for xx in range(w):
                filled = any(x - minx == xx and y - miny == yy for x, y in cells)
                row += (FG[snap.next_kinds[0]] + "\u2588\u2588" + RESET) if filled else "  "
            lines.append(row)
        lines += [
            "",
            f"SCORE  {snap.score}",
            f"LINES  {snap.lines}",
            f"LEVEL  {snap.level}",
            "",
            "left/right move",
            "down  soft drop",
            "up/x  rotate",
            "space hard drop",
            "c     hold",
            f"HOLD  {snap.hold_kind or '-'}",
            "p pause  q quit",
        ]
        if snap.game_over:
            lines += ["", RED + "GAME OVER" + RESET, "press r to restart"]
        elif paused:
            lines += ["", YELLOW + "PAUSED" + RESET]
        return lines