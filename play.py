"""Step 1 master loop: global keyboard input + gravity + text renderer.

Run:  python play.py           (interactive)
      python play.py --demo    (scripted playthrough, prints a few frames)
"""
from __future__ import annotations

import random
import sys
import time

import msvcrt

from game_core import Game
from text_renderer import TextRenderer

ARROWS = {b"H": "up", b"P": "down", b"K": "left", b"M": "right"}


def read_key():
    """Return a symbolic key name, or None if no input is pending."""
    if not msvcrt.kbhit():
        return None
    b = msvcrt.getch()
    if b == b"\xe0":
        return ARROWS.get(msvcrt.getch())
    if b == b"\x1b":
        return "p"
    return b.decode("latin-1", "replace").lower()


def main():
    game = Game()
    renderer = TextRenderer()
    paused = False
    last_grav = time.perf_counter()

    while True:
        # Drain all pending keys each frame so fast presses are not lost.
        while True:
            k = read_key()
            if k is None:
                break
            if k == "q":
                return
            if game.game_over:
                if k == "r":
                    game = Game()
                    paused = False
                    last_grav = time.perf_counter()
                continue
            if k == "p":
                paused = not paused
            elif paused:
                continue
            elif k in ("left",):
                game.move(-1)
            elif k in ("right",):
                game.move(1)
            elif k in ("down",):
                game.soft_drop()
            elif k in ("up", "x"):
                game.rotate(True)
            elif k == "z":
                game.rotate(False)
            elif k == " ":
                game.hard_drop()
            elif k == "c":
                game.hold()

        now = time.perf_counter()
        if not paused and not game.game_over and now - last_grav >= game.gravity_delay():
            result = game.tick()
            last_grav = now
            if result == "locked":
                last_grav = now  # fresh piece gets a fresh timer

        renderer.draw(game.snapshot(), paused=paused)
        time.sleep(0.005)


def demo(seed=9, steps=2500):
    """Scripted playthrough so the whole pipeline can be verified headlessly."""
    game = Game(seed=seed)
    renderer = TextRenderer()
    rng = random.Random(seed)
    for i in range(steps):
        r = rng.random()
        if r < 0.15:
            game.rotate()
        elif r < 0.35:
            game.move(rng.choice([-1, 1]))
        elif r < 0.55:
            game.soft_drop()
        elif r < 0.8:
            game.tick()
        else:
            game.hard_drop()
        if i % 400 == 0 or game.game_over:
            renderer.draw(game.snapshot())
            time.sleep(0.02)
        if game.game_over:
            break
    snap = game.snapshot()
    print(f"demo done: game_over={snap.game_over} lines={snap.lines} score={snap.score}")


if __name__ == "__main__":
    try:
        if "--demo" in sys.argv:
            demo()
        else:
            main()
    except KeyboardInterrupt:
        pass