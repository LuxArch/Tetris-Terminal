"""Headless tests for game_core. Run: python test_core.py"""
from __future__ import annotations

import random

from game_core import (Game, Piece, BOARD_W, BOARD_H, QUEUE_LEN, SHAPES,
                       BOX, FOLLOW_GAP, SPACING)


def _distinct_rotations(kind):
    seen = set()
    p = Piece(kind, 0, 0)
    for _ in range(4):
        seen.add(tuple(sorted(p.cells())))
        p.rot = (p.rot + 1) % 4
    return len(seen)


def test_rotations():
    assert _distinct_rotations("O") == 1
    # I has 4 distinct coordinate states in its 4x4 box (SRS-like),
    # as do T/S/Z/J/L; only O is rotation-invariant.
    for k in "ISTZJL":
        assert _distinct_rotations(k) == 4, k


def test_wall_collision():
    g = Game(seed=0)
    for _ in range(20):
        g.move(-1)
    assert min(x for x, _ in g.piece.cells()) >= 0
    for _ in range(20):
        g.move(1)
    assert max(x for x, _ in g.piece.cells()) < BOARD_W


def test_no_overlap_after_random_moves():
    g = Game(seed=1)
    rng = random.Random(1)
    for _ in range(500):
        r = rng.random()
        if r < 0.2:
            g.rotate()
        elif r < 0.5:
            g.move(rng.choice([-1, 1]))
        else:
            g.tick()
        if g.piece:
            for x, y in g.piece.cells():
                assert 0 <= x < BOARD_W and y < BOARD_H
                if y >= 0:
                    assert g.board[y][x] is None


def test_line_clear():
    g = Game(seed=2)
    for x in range(BOARD_W):
        if x != 4:
            g.board[BOARD_H - 1][x] = "J"
    # Vertical I occupies rel x=2; place it so absolute column is 4.
    g.piece = Piece("I", 4 - 2, 0)
    g.piece.rot = 1
    assert [x for x, _ in g.piece.cells()] == [4] * 4
    before = sum(c is not None for row in g.board for c in row)
    n_piece = len(g.piece.cells())
    g.hard_drop()
    after = sum(c is not None for row in g.board for c in row)
    assert g.lines == 1
    assert after == before + n_piece - BOARD_W  # piece lands, one row removed
    assert "J" not in g.board[BOARD_H - 1]
    assert g.score >= 100


def test_double_clear_with_O():
    g = Game(seed=4)
    for y in (BOARD_H - 1, BOARD_H - 2):
        for x in range(BOARD_W):
            if x not in (4, 5):
                g.board[y][x] = "L"
    g.piece = Piece("O", 4, BOARD_H - 4)
    g.hard_drop()
    assert g.lines == 2
    assert g.score >= 300


def test_game_over():
    g = Game(seed=3)
    g.board = [["Z"] * BOARD_W for _ in range(BOARD_H)]
    # Piece spawns fully above the board; it cannot descend, so hard-drop
    # locks it above the board -> top-out.
    g.hard_drop()
    assert g.game_over
    assert g.piece is None


def test_hold_from_empty():
    g = Game(seed=5)
    first = g.piece.kind
    preview = g.queue[0]
    assert g.hold()
    assert g.hold_kind == first
    assert g.piece.kind == preview
    assert g.hold_used
    # second hold on the same piece is a no-op
    kind_before = g.piece.kind
    assert not g.hold()
    assert g.piece.kind == kind_before
    assert g.hold_kind == first


def test_hold_swap_after_lock():
    g = Game(seed=5)
    first = g.piece.kind
    g.hold()                    # hold = first, active = preview
    g.hard_drop()               # preview locks; hold_used resets
    assert not g.hold_used
    assert g.hold_kind == first  # hold still holds the first piece
    active_now = g.piece.kind    # fresh piece from the bag/next
    assert g.hold()              # swap: hold gets active_now, active gets first
    assert g.hold_kind == active_now
    assert g.piece.kind == first


def test_hold_reset_on_new_piece():
    g = Game(seed=5)
    g.hold()
    assert g.hold_used
    g.hard_drop()
    assert not g.hold_used


def test_virtual_spawn_above_board():
    for seed in range(20):
        g = Game(seed=seed)
        assert max(y for _, y in g.piece.cells()) < 0
    g2 = Game(seed=1)
    g2.spawn_above = 6
    g2._make_piece("T")
    assert min(y for _, y in g2.piece.cells()) == -6


def test_virtual_side_walls():
    g = Game(seed=0)
    for _ in range(20):
        g.move(-1)
    assert min(x for x, _ in g.piece.cells()) >= 0
    for _ in range(20):
        g.move(1)
    assert max(x for x, _ in g.piece.cells()) < BOARD_W
    # still above the board; board untouched
    assert all(y < 0 for _, y in g.piece.cells())
    assert all(c is None for row in g.board for c in row)


def test_topout_locks_above_board():
    g = Game(seed=2)
    for y in (0, 1):
        for x in range(BOARD_W):
            g.board[y][x] = "J"
    g.hard_drop()
    assert g.game_over
    assert g.board[0][0] == "J"  # board untouched by the topped-out lock


def test_random_play():
    for seed in (7, 42, 1234):
        g = Game(seed=seed)
        rng = random.Random(seed)
        steps = 0
        while steps < 5000 and not g.game_over:
            r = rng.random()
            if r < 0.15:
                g.rotate()
            elif r < 0.35:
                g.move(rng.choice([-1, 1]))
            elif r < 0.55:
                g.soft_drop()
            elif r < 0.8:
                g.tick()
            else:
                g.hard_drop()
            steps += 1
            if g.piece:
                for x, y in g.piece.cells():
                    assert 0 <= x < BOARD_W and y < BOARD_H
                    if y >= 0:
                        assert g.board[y][x] is None
        assert len(g.board) == BOARD_H
        assert all(len(row) == BOARD_W for row in g.board)
        assert g.score >= 0
        print(f"  seed {seed}: steps={steps} game_over={g.game_over} "
              f"lines={g.lines} score={g.score}")


def test_grow_shifts_cells_and_piece():
    g = Game(seed=9)
    g.board[BOARD_H - 1][0] = "J"          # locked at the bottom row
    pcells = g.piece.cells()
    g.grow(3)
    assert len(g.board) == BOARD_H + 3
    assert g.board[BOARD_H + 2][0] == "J"  # bottom-anchored: same screen row
    assert all(c is None for row in g.board[:3] for c in row)  # new rows empty
    assert [y for _, y in g.piece.cells()] == [y + 3 for _, y in pcells]


def test_shrink_requires_empty_rows():
    g = Game(seed=9)
    g.grow(2)
    assert len(g.board) == BOARD_H + 2
    assert g.shrink(2)                      # empty rows -> ok
    assert len(g.board) == BOARD_H
    g.board[0][3] = "T"
    assert not g.shrink(1)                  # locked cell blocks the cut
    assert len(g.board) == BOARD_H
    g.board[0][3] = None
    assert g.shrink(1)                      # empty -> ok
    assert len(g.board) == BOARD_H - 1
    # piece shifted UP with the board top (screen-fixed) -> still above it
    assert all(y < 0 for _, y in g.piece.cells())


def test_queue_always_full():
    g = Game(seed=11)
    assert len(g.queue) == QUEUE_LEN
    assert all(k in SHAPES for k in g.queue)
    for _ in range(30):
        g.hard_drop()
        assert len(g.queue) == QUEUE_LEN
        assert all(k in SHAPES for k in g.queue)


def test_queue_init_positions():
    g = Game(seed=3, spawn_above=3, rows=BOARD_H)
    assert g.qrows[0] == g.piece.y - FOLLOW_GAP
    assert g.qrows[1] == g.qrows[0] - SPACING
    assert g.qrows[2] == g.qrows[1] - SPACING


def test_queue_follows_and_catches_up():
    g = Game(seed=3, spawn_above=2, rows=BOARD_H)
    g.qrows = [-50.0, -55.0, -60.0]          # far above: must fall
    g.advance_queue(0.1, 10.0)               # max 1.0 row per call
    assert g.qrows[0] == -49.0
    for _ in range(300):                     # settle onto the chained targets
        g.advance_queue(0.1, 10.0)
    head = g.piece.y - FOLLOW_GAP
    assert g.qrows[0] == head
    assert g.qrows[1] == head - SPACING
    assert g.qrows[2] == head - 2 * SPACING


def test_queue_never_moves_up():
    g = Game(seed=3, spawn_above=2, rows=BOARD_H)
    g.piece.y = -2                           # active near the top
    g.qrows = [-1.0, -6.0, -11.0]            # all below their targets
    for _ in range(50):
        g.advance_queue(0.1, 10.0)
    assert g.qrows == [-1.0, -6.0, -11.0]    # unchanged: never rises


def test_queue_columns_center_under_active():
    g = Game(seed=3, spawn_above=2, rows=BOARD_H)
    ax, ak = g.piece.x, g.piece.kind
    for k, c in zip(g.queue, g.qcols):
        want = max(0, min(BOARD_W - BOX[k], ax + (BOX[ak] - BOX[k]) // 2))
        assert c == want


def test_queue_columns_follow_sideways():
    g = Game(seed=3, spawn_above=2, rows=BOARD_H)
    before = list(g.qcols)
    assert g.move(-1)                        # centred spawn: room to the left
    assert g.qcols != before                 # queue shifted with the piece
    ax, ak = g.piece.x, g.piece.kind
    for k, c in zip(g.queue, g.qcols):
        want = max(0, min(BOARD_W - BOX[k], ax + (BOX[ak] - BOX[k]) // 2))
        assert c == want


def test_queue_columns_clamp_at_walls():
    g = Game(seed=3, spawn_above=2, rows=BOARD_H)
    for _ in range(20):
        g.move(-1)                           # hard against the left wall
    assert min(x for x, _ in g.piece.cells()) == 0
    for k, c in zip(g.queue, g.qcols):
        assert 0 <= c and c + BOX[k] <= BOARD_W
    for _ in range(40):
        g.move(1)                            # hard against the right wall
    assert max(x for x, _ in g.piece.cells()) == BOARD_W - 1
    for k, c in zip(g.queue, g.qcols):
        assert 0 <= c and c + BOX[k] <= BOARD_W


def test_queue_rigid_follow_single_row():
    g = Game(seed=3, spawn_above=2, rows=BOARD_H)
    for _ in range(200):                     # settle the queue onto its targets
        g.advance_queue(0.1, 10.0)
    before = list(g.qrows)
    assert g.tick() == "moved"               # piece falls one row
    g.advance_queue(0.1, 10.0)               # rigid: queue moves the same row
    assert g.qrows == [q + 1 for q in before]


def test_queue_catchup_uses_fall_speed_not_rigid():
    g = Game(seed=3, spawn_above=2, rows=BOARD_H)
    g.qrows = [-50.0, -55.0, -60.0]          # far above the targets
    g.advance_queue(0.1, 5.0)                # max_dy = 0.5 rows this call
    # piece has not moved (delta=0), so the rigid branch must NOT fire:
    # the queue falls at fall speed (0.5), not rigidly (+1/+2).
    assert g.qrows == [-49.5, -54.5, -59.5]


def test_promote_head_becomes_active():
    g = Game(seed=3, spawn_above=3, rows=BOARD_H)
    head_kind = g.queue[0]
    g.qrows = [4.4, -2.0, -7.0]
    g.qcols = [6, 6, 6]                      # head's current column (spawn col is 3)
    g._promote()
    assert g.piece is not None and g.piece.kind == head_kind
    assert g.piece.y == 4                    # round(4.4)
    assert g.piece.x == 6                    # promotes at its CURRENT column
    assert len(g.queue) == QUEUE_LEN
    assert g.qrows[0] == -2.0 and g.qrows[1] == -7.0   # shifted up in order
    assert g.qrows[2] == -g.spawn_above                # new tail at work-area top


def test_lock_promotes_via_hard_drop():
    g = Game(seed=5, spawn_above=3, rows=BOARD_H)
    head_kind = g.queue[0]
    g.qrows[0] = 6.0
    g.hard_drop()                     # active locks at the bottom; head promotes
    assert g.piece is not None and g.piece.kind == head_kind
    assert g.piece.y == 6


def test_promote_lifts_when_blocked():
    g = Game(seed=3, spawn_above=3, rows=BOARD_H)
    head_kind = g.queue[0]
    g.qcols = [6, 6, 6]
    col = g.qcols[0]
    for y in range(4, BOARD_H):       # fill below the head's target row
        for dx in range(BOX[head_kind]):
            g.board[y][col + dx] = "O"
    g.qrows[0] = 4.4
    g._promote()
    assert not g.game_over
    assert g.piece is not None and g.piece.kind == head_kind
    assert g.piece.y < 4              # lifted to the first free row
    assert g.piece.x == col           # lifted in place (same column)


def test_promote_game_over_when_virtual_rows_full():
    g = Game(seed=3, spawn_above=1, rows=BOARD_H)
    head_kind = g.queue[0]
    g.qcols = [6, 6, 6]
    col = g.qcols[0]
    for y in range(6):                # fill the head's column region
        for dx in range(BOX[head_kind]):
            g.board[y][col + dx] = "O"
    g.qrows[0] = 0.4
    g._promote()
    assert g.game_over
    assert g.piece is None


def test_promote_does_not_spuriously_rigid_shift():
    # After promotion the new active row must become advance_queue's _prev_ay,
    # so the next frame sees delta==0 and does NOT rigidly shift the queue by
    # an arbitrary leftover delta from the old active piece.
    g = Game(seed=3, spawn_above=2)
    g.piece = Piece("Z", 3, 3)        # old active parked at row 3
    g._prev_ay = 3.0
    g.qcols = [6, 6, 6]
    g.qrows = [4.0, -1.0, -6.0]       # head queued at row 4
    g._promote()                      # new active at round(4.0) = 4
    assert g.piece is not None and g.piece.y == 4
    q0 = g.qrows[0]
    g.advance_queue(0.1, 0.0)         # speed 0 -> catch-up cannot move anything
    assert g.qrows[0] == q0           # delta==0, so NO rigid shift


def test_qrows_shift_on_resize():
    g = Game(seed=3, spawn_above=2, rows=BOARD_H)
    before = list(g.qrows)
    g.grow(3)
    assert g.qrows == [q + 3 for q in before]
    assert g.shrink(3)
    assert g.qrows == before


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print("All logic tests passed.")