"""Pure Tetris game logic. No Win32, no terminal I/O - renderer-agnostic.

Coordinate system: x grows right, y grows down. Board cells hold None (empty)
or a tetromino letter ('I','O','T','S','Z','J','L').

Design notes:
- Rotation uses simple wall-kick offsets, not full SRS. Good enough for
  steps 1-3; upgrade later if you want guideline rotation.
- Pieces spawn fully ABOVE the visible board (virtual rows, y < 0); side
  walls still apply there, the board only collides for y >= 0. Top-out
  happens when a piece LOCKS with cells above the board.
- Gravity is driven by the caller: gravity_delay() returns seconds per cell.
- Rendering only ever sees a Snapshot (immutable-ish dataclass).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

BOARD_W = 10
BOARD_H = 20        # DEFAULT board height; the board can grow/shrink
QUEUE_LEN = 3       # preview queue (rendered as real piece windows)
FOLLOW_GAP = 6      # rows between the active piece and the queue head
SPACING = 5         # rows between consecutive queue pieces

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
    board: list            # len(board) rows of BOARD_W, None or letter
    piece_cells: tuple     # absolute (x, y) of the active piece
    piece_kind: str | None
    next_kinds: tuple      # QUEUE_LEN upcoming kinds (queue[0] = next active)
    hold_kind: str | None
    score: int
    lines: int
    level: int
    game_over: bool
    ghost_cells: tuple = ()  # where the active piece would land


class Game:
    def __init__(self, seed=None, spawn_above=2, rows=BOARD_H):
        self.rng = random.Random(seed)
        self.board = [[None] * BOARD_W for _ in range(rows)]
        self.score = 0
        self.lines = 0
        self.level = 1
        self.game_over = False
        self.hold_kind = None
        self.hold_used = False
        # Virtual rows above the board: the piece's TOPMOST cell spawns at
        # y = -spawn_above. The master sets this from the monitor work area
        # so pieces spawn at the top of the screen and fall onto the board.
        self.spawn_above = int(spawn_above)
        self._bag = []
        self.queue = [self._draw() for _ in range(QUEUE_LEN)]
        self.piece = None
        self.aim = None  # (x, y, rot) chosen with the mouse
        self._spawn()
        # Queue pieces are a continuous procession trailing the active piece:
        # each has a fractional row position qrows[i] (float; negative = above
        # the board). The head starts FOLLOW_GAP above the spawn position.
        base = self.piece.y if self.piece is not None else -self.spawn_above
        self.qrows = [base - FOLLOW_GAP - SPACING * i for i in range(QUEUE_LEN)]

    # ---- internals ----------------------------------------------------
    def _draw(self):
        """7-bag randomizer."""
        if not self._bag:
            self._bag = list("IOTSZJL")
            self.rng.shuffle(self._bag)
        return self._bag.pop()

    def _spawn(self):
        kind = self.queue.pop(0)
        self.queue.append(self._draw())
        self._make_piece(kind)
        self.hold_used = False
        if not self._fits(self.piece.cells()):
            self.game_over = True
            self.piece = None

    def _make_piece(self, kind):
        """Spawn so the piece's TOPMOST cell sits at y = -spawn_above."""
        min_y = min(y for _, y in SHAPES[kind])
        self.piece = Piece(kind, (BOARD_W - BOX[kind]) // 2,
                           -self.spawn_above - min_y)

    def _fits(self, cells):
        for x, y in cells:
            if x < 0 or x >= BOARD_W or y >= len(self.board):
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
        cleared = len(self.board) - len(kept)
        if cleared:
            self.board = [[None] * BOARD_W for _ in range(cleared)] + kept
            self.lines += cleared
            self.level = self.lines // 10 + 1
            self.score += (100, 300, 500, 800)[cleared - 1] * self.level

    def _lock(self):
        kind = self.piece.kind
        cells = self.piece.cells()
        self.piece = None
        self.aim = None
        topped_out = False
        wrote = False
        for x, y in cells:
            if y < 0:
                topped_out = True  # locked partially above the board
                continue
            self.board[y][x] = kind
            wrote = True
        if wrote:
            self._clear_lines()
        if topped_out:
            self.game_over = True
        else:
            self._promote()

    def _head_target(self):
        """Target row for the head of the queue: FOLLOW_GAP above the active
        piece, or the spawn row when there is no active piece."""
        if self.piece is not None:
            return self.piece.y - FOLLOW_GAP
        kind = self.queue[0]
        min_y = min(y for _, y in SHAPES[kind])
        return -self.spawn_above - min_y

    def advance_queue(self, dt, speed):
        """Move every queue piece down toward its target. Never moves upward;
        speed is rows/sec (the fast-fall rate) so the procession catches up
        and then trails the active piece at its pace."""
        if self.game_over or dt <= 0:
            return
        max_dy = max(0.0, speed) * dt
        head_target = self._head_target()
        for i in range(QUEUE_LEN):
            target = head_target - SPACING * i
            if target > self.qrows[i]:
                self.qrows[i] = min(target, self.qrows[i] + max_dy)

    def _promote(self):
        """The head of the queue becomes the new active piece AT ITS CURRENT
        row (rounded, spawn column). If that collides with locked cells the
        piece is lifted to the first free row; if no free row exists within
        the virtual rows above the board, the game is over. The remaining
        pieces shift up in order and a new tail enters at the work-area top."""
        kind = self.queue.pop(0)
        self.queue.append(self._draw())
        r = int(round(self.qrows[0]))
        self.qrows = self.qrows[1:] + [-self.spawn_above]
        x = (BOARD_W - BOX[kind]) // 2
        piece = Piece(kind, x, r)
        while r > -self.spawn_above and not self._fits(piece.cells()):
            r -= 1
            piece = Piece(kind, x, r)
        if not self._fits(piece.cells()):
            self.game_over = True
            self.piece = None
            return
        self.piece = piece
        self.hold_used = False

    # ---- variable board height (terminal resize) ------------------------
    # The board is anchored to the BOTTOM of the terminal. Growing adds empty
    # rows at the top; shrinking removes the top rows (only when they hold no
    # locked cells). Screen positions stay fixed, so locked cells and the
    # active piece shift by k rows opposite to the resize. A piece above the
    # board never blocks a shrink: after `piece.y -= k` it is still above it.
    def grow(self, k):
        if k <= 0:
            return
        self.board = [[None] * BOARD_W for _ in range(k)] + self.board
        if self.piece is not None:
            self.piece.y += k
        self.qrows = [q + k for q in self.qrows]

    def shrink(self, k):
        """Returns False when the top k rows hold locked cells."""
        if k <= 0:
            return True
        if k > len(self.board):
            return False
        if any(c is not None for row in self.board[:k] for c in row):
            return False
        del self.board[:k]
        if self.piece is not None:
            self.piece.y -= k
        self.qrows = [q - k for q in self.qrows]
        return True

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

    def hold(self):
        """Swap the active piece with the hold slot. One swap per piece.
        Returns False if hold is unavailable or already used this piece."""
        if self.game_over or self.piece is None or self.hold_used:
            return False
        cur = self.piece.kind
        if self.hold_kind is None:
            self.hold_kind = cur
            self._make_piece(self.queue.pop(0))
            self.queue.append(self._draw())
            self.qrows = self.qrows[1:] + [-self.spawn_above]
        else:
            old = self.hold_kind
            self.hold_kind = cur
            self._make_piece(old)
        if not self._fits(self.piece.cells()):
            self.game_over = True
            self.piece = None
        self.hold_used = True
        return True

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

    def ghost_cells(self):
        """Cells the active piece would occupy after a hard drop."""
        if self.piece is None:
            return ()
        if self.aim is not None:
            return tuple(self._cells_at(*self.aim))
        cells = self.piece.cells()
        while True:
            lower = [(x, y + 1) for x, y in cells]
            if not self._fits(lower):
                return tuple(cells)
            cells = lower

    # ---- mouse aiming --------------------------------------------------
    def _cells_at(self, x, y, rot):
        p = Piece(self.piece.kind, x, y)
        p.rot = rot
        return p.cells()

    def _turned(self, state, step):
        """State after rotating with the same wall kicks as rotate()."""
        x, y, rot = state
        rot = (rot + step) % 4
        for kx, ky in KICKS:
            if self._fits(self._cells_at(x + kx, y + ky, rot)):
                return x + kx, y + ky, rot
        return None

    def reachable(self):
        """Every (x, y, rot) the active piece can get to with legal moves."""
        start = (self.piece.x, self.piece.y, self.piece.rot)
        seen, todo = {start}, [start]
        while todo:
            x, y, rot = state = todo.pop()
            found = [(nx, ny, rot) for nx, ny in ((x - 1, y), (x + 1, y), (x, y + 1))
                     if self._fits(self._cells_at(nx, ny, rot))]
            found += [t for t in (self._turned(state, 1), self._turned(state, -1))
                      if t is not None and t[1] >= start[1] - 2]
            for n in found:
                if n not in seen:
                    seen.add(n)
                    todo.append(n)
        return seen

    def aim_at(self, col, row, rot=None):
        """Aim at the resting place that best matches the pointed cell, tucks
        and spins included. rot limits the choice to one rotation."""
        self.aim = None
        if self.game_over or self.piece is None:
            return
        states = self.reachable()
        height = len(self.board)

        def solid(x, y):
            return (x < 0 or x >= BOARD_W or y >= height
                    or (y >= 0 and self.board[y][x] is not None))

        def rank(state):
            cells = self._cells_at(*state)
            dx = sum(x for x, _ in cells) / 4 - col
            dy = sum(y for _, y in cells) / 4 - row
            touching = sum(solid(x + a, y + b) for x, y in cells
                           for a, b in ((1, 0), (-1, 0), (0, 1))
                           if (x + a, y + b) not in cells)
            if (col, row) in cells:
                return (0, 0, 0, dx * dx + dy * dy - 0.5 * touching, state)
            return (1, state[2] != self.piece.rot,
                    all(x != col for x, _ in cells),
                    16 * dx * dx + dy * dy, state)

        resting = [s for s in states
                   if (rot is None or s[2] == rot)
                   and not self._fits(self._cells_at(s[0], s[1] + 1, s[2]))
                   and all(y >= 0 for _, y in self._cells_at(*s))]
        if not resting:
            return
        self.aim = min(resting, key=rank)
        # turn and slide the falling piece toward the target when possible
        x, _, r = self.aim
        if (x, self.piece.y, r) in states:
            self.piece.x, self.piece.rot = x, r

    def drop_to_aim(self):
        """Lock the piece in the aimed place."""
        x, y, rot = self.aim
        self.score += 2 * max(0, y - self.piece.y)
        self.piece.x, self.piece.y, self.piece.rot = x, y, rot
        self._lock()

    def snapshot(self):
        return Snapshot(
            board=[row[:] for row in self.board],
            piece_cells=tuple(self.piece.cells()) if self.piece else (),
            piece_kind=self.piece.kind if self.piece else None,
            next_kinds=tuple(self.queue),
            hold_kind=self.hold_kind,
            score=self.score,
            lines=self.lines,
            level=self.level,
            game_over=self.game_over,
            ghost_cells=self.ghost_cells(),
        )