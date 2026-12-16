"""Headless tests for game_core. Run: python test_core.py"""
from __future__ import annotations

import random

from game_core import Game, Piece, BOARD_W, BOARD_H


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
    g._spawn()
    assert g.game_over
    assert g.piece is None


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


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print("All logic tests passed.")