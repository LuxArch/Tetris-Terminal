"""Pure Tetris game logic. No Win32, no terminal I/O - renderer-agnostic.

Coordinate system: x grows right, y grows down. Board cells hold None (empty)
or a tetromino letter ('I','O','T','S','Z','J','L').

Design notes:
- Rotation uses simple wall-kick offsets, not full SRS. Good enough for
  steps 1-3; upgrade later if you want guideline rotation.
- Pieces spawn fully inside the visible board (top row); no hidden buffer.
- Gravity is driven by the caller: gravity_delay() returns seconds per cell.
- Rendering only ever sees a Snapshot (immutable-ish dataclass).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

BOARD_W = 10
BOARD_H = 20

# Cells as (x, y) inside a per-shape bounding box, y down.
SHAPES = {
    "I": [(0, 1), (1, 1), (2, 1), (3, 1)],
    "O": [(0, 0), (1, 0), (0, 1), (1, 1)],
    "T": [(1, 0), (0, 1), (1, 1), (2, 1)],
    "S": [(1, 0), (2, 0), (0, 1), (1, 1)],
    "Z": [(0, 0), (1, 0), (1, 1), (2, 1)],
    "J": [(0, 0), (0, 1), (1, 1), (2, 1)],
    "L": [(2, 0), (0, 1), (1, 1), (2, 1)],
}
BOX = {"I": 4, "O": 2, "T": 3, "S": 3, "Z": 3, "J": 3, "L": 3}

# Simple wall kicks tried on rotation, in order.
KICKS = [(0, 0), (-1, 0), (1, 0), (0, -1), (-2, 0), (2, 0)]


def rotate_cw(cells, n):
    """Rotate cells 90 deg clockwise inside an n x n box."""
    return [(n - 1 - y, x) for x, y in cells]


class Piece:
    def __init__(self, kind, x, y):
        self.kind = kind
        self.x = x
        self.y = y
        self.rot = 0

    def cells(self):
        base = SHAPES[self.kind]
        n = BOX[self.kind]
        for _ in range(self.rot % 4):
            base = rotate_cw(base, n)
        return [(self.x + x, self.y + y) for x, y in base]


@dataclass(frozen=True)
class Snapshot:
    """Everything a renderer needs. No Win32, no logic."""
    board: list            # BOARD_H rows of BOARD_W, None or letter
    piece_cells: tuple     # absolute (x, y) of the active piece
    piece_kind: str | None
    next_kind: str
    score: int
    lines: int
    level: int
    game_over: bool


class Game:
    def __init__(self, seed=None):
        self.rng = random.Random(seed)
        self.board = [[None] * BOARD_W for _ in range(BOARD_H)]
        self.score = 0
        self.lines = 0
        self.level = 1
        self.game_over = False
        self._bag = []
        self.next_kind = self._draw()
        self.piece = None
        self._spawn()

    # ---- internals ----------------------------------------------------
    def _draw(self):
        """7-bag randomizer."""
        if not self._bag:
            self._bag = list("IOTSZJL")
            self.rng.shuffle(self._bag)
        return self._bag.pop()

    def _spawn(self):
        kind = self.next_kind
        self.next_kind = self._draw()
        self.piece = Piece(kind, (BOARD_W - BOX[kind]) // 2, 0)
        if not self._fits(self.piece.cells()):
            self.game_over = True
            self.piece = None

    def _fits(self, cells):
        for x, y in cells:
            if x < 0 or x >= BOARD_W or y >= BOARD_H:
                return False
            if y >= 0 and self.board[y][x] is not None:
                return False
        return True

    def _step_down(self):
        cells = [(x, y + 1) for x, y in self.piece.cells()]
        if self._fits(cells):
            self.piece.y += 1
            return True
        return False

    def _clear_lines(self):
        kept = [row for row in self.board if any(c is None for c in row)]
        cleared = BOARD_H - len(kept)
        if cleared:
            self.board = [[None] * BOARD_W for _ in range(cleared)] + kept
            self.lines += cleared
            self.level = self.lines // 10 + 1
            self.score += (100, 300, 500, 800)[cleared - 1] * self.level

    def _lock(self):
        kind = self.piece.kind
        cells = self.piece.cells()
        self.piece = None
        topped_out = False
        for x, y in cells:
            if y < 0:
                topped_out = True  # locked partially above the board
                continue
            self.board[y][x] = kind
        self._clear_lines()
        if topped_out:
            self.game_over = True
        else:
            self._spawn()

    # ---- public API (what input handlers call) ------------------------
    def move(self, dx):
        if self.game_over or self.piece is None:
            return False
        cells = [(x + dx, y) for x, y in self.piece.cells()]
        if self._fits(cells):
            self.piece.x += dx
            return True
        return False

    def rotate(self, cw=True):
        if self.game_over or self.piece is None:
            return False
        old_rot = self.piece.rot
        self.piece.rot = (self.piece.rot + (1 if cw else -1)) % 4
        for kx, ky in KICKS:
            shifted = [(x + kx, y + ky) for x, y in self.piece.cells()]
            if self._fits(shifted):
                self.piece.x += kx
                self.piece.y += ky
                return True
        self.piece.rot = old_rot
        return False

    def soft_drop(self):
        if self.game_over or self.piece is None:
            return False
        if self._step_down():
            self.score += 1
            return True
        return False

    def hard_drop(self):
        if self.game_over or self.piece is None:
            return 0
        dist = 0
        while self._step_down():
            dist += 1
        self.score += 2 * dist
        self._lock()
        return dist

    def tick(self):
        """One gravity step. Returns 'moved', 'locked', or 'none'."""
        if self.game_over or self.piece is None:
            return "none"
        if self._step_down():
            return "moved"
        self._lock()
        return "locked"

    def gravity_delay(self):
        """Seconds per cell of natural gravity at the current level."""
        return max(0.05, 0.8 * 0.88 ** (self.level - 1))

    def snapshot(self):
        return Snapshot(
            board=[row[:] for row in self.board],
            piece_cells=tuple(self.piece.cells()) if self.piece else (),
            piece_kind=self.piece.kind if self.piece else None,
            next_kind=self.next_kind,
            score=self.score,
            lines=self.lines,
            level=self.level,
            game_over=self.game_over,
        )