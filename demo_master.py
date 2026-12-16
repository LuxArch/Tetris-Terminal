"""Step 3 demo: the ground and the active piece are each a REAL console window.

Master owns: game logic (game_core), global input (GetAsyncKeyState), window
positioning (SetWindowPos), z-order, and the shared state file. Children are dumb
renderers (demo_child.py). Collision is decided by game_core cells, never by
window rects.

Run:        python demo_master.py
Self-test:  python demo_master.py --selftest
Controls:   Left/Right move, Up rotate, Down soft-drop, Space hard-drop,
            q quit, r restart after game over.
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import time

import ctypes
from ctypes import wintypes as wt

import calibration as cal
from game_core import Game

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "demo_state.json")
GROUND_REPORT = os.path.join(HERE, "demo_ground_report.txt")
PIECE_REPORT = os.path.join(HERE, "demo_piece_report.txt")
GROUND_TITLE = "TETRIS-DEMO-GROUND"
PIECE_TITLE = "TETRIS-DEMO-PIECE"
CREATE_NEW_CONSOLE = 0x00000010
RESPAWN_DELAY = 0.35  # seconds the piece window stays hidden after landing

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)

u32.SetProcessDPIAware.restype = wt.BOOL
u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
u32.GetAsyncKeyState.restype = wt.WORD
u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wt.UINT]
u32.SetWindowPos.restype = wt.BOOL
u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
u32.ShowWindow.restype = wt.BOOL
u32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
u32.FindWindowW.restype = wt.HWND

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
HWND_TOP = 0
SW_HIDE = 0
SW_SHOW = 5

VK = {"left": 0x25, "right": 0x27, "up": 0x26, "down": 0x28,
      "space": 0x20, "q": 0x51, "r": 0x52}
_last = {}


def poll_keys():
    """Names of keys that transitioned to 'down' this frame (rising edge)."""
    out = []
    for name, vk in VK.items():
        down = (u32.GetAsyncKeyState(vk) & 0x8000) != 0
        if down and not _last.get(name):
            out.append(name)
        _last[name] = down
    return out


def spawn(role, title, report):
    if os.path.exists(report):
        os.remove(report)
    return subprocess.Popen(
        ["conhost.exe", sys.executable, os.path.join(HERE, "demo_child.py"),
         role, STATE, report, title],
        creationflags=CREATE_NEW_CONSOLE,
    )


def wait_ready(report, timeout=20.0):
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        try:
            with open(report, encoding="utf-8") as f:
                txt = f.read()
            if "READY" in txt:
                return txt
        except OSError:
            pass
        time.sleep(0.05)
    raise RuntimeError(f"child {report!r} never became READY")


def parse_report(txt):
    d = {}
    for line in txt.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d[k] = v
    return d


def _replace_retry(src, dst, tries=20, delay=0.005):
    """os.replace that tolerates the child briefly holding dst open (WinError 5)."""
    for _ in range(tries):
        try:
            os.replace(src, dst)
            return True
        except PermissionError:
            time.sleep(delay)
    return False


def write_state(board_seq, game):
    st = {
        "board_seq": board_seq,
        "board": game.board,
        "piece": ({"kind": game.piece.kind, "rot": game.piece.rot}
                  if game.piece else None),
    }
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f)
    # If it still fails, skip: the state is rewritten every frame.
    _replace_retry(tmp, STATE)


def write_quit():
    try:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump({"quit": True}, f)
    except OSError:
        pass


def position_piece(piece, origin, bw, bh, hwnd):
    x = origin[0] + piece.x * bw
    y = origin[1] + piece.y * bh
    u32.SetWindowPos(hwnd, None, x, y, 0, 0,
                     SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)


def run_game(origin, bw, bh, ground_hwnd, piece_hwnd, selftest=False):
    game = Game(seed=None if not selftest else 42)
    board_seq = 0
    last_grav = time.perf_counter()
    pause_until = 0.0
    printed_over = False

    if game.piece:
        position_piece(game.piece, origin, bw, bh, piece_hwnd)
    # Bring the active piece above the ground (HWND_TOP needs z-order enabled),
    # without moving it (SWP_NOMOVE) or activating it.
    u32.SetWindowPos(piece_hwnd, HWND_TOP, 0, 0, 0, 0,
                     SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
    u32.ShowWindow(piece_hwnd, SW_SHOW)
    write_state(board_seq, game)

    if selftest:
        time.sleep(0.4)
        for _ in range(6):
            game.tick()
            write_state(board_seq, game)
            if game.piece:
                position_piece(game.piece, origin, bw, bh, piece_hwnd)
            time.sleep(0.12)
        g_alive = bool(u32.FindWindowW(None, GROUND_TITLE))
        p_alive = bool(u32.FindWindowW(None, PIECE_TITLE))
        print(f"children alive after gravity ticks: ground={g_alive} "
              f"piece={p_alive}")
        if not (g_alive and p_alive):
            raise RuntimeError("a child window died during the self-test")
        print("SELFTEST OK: windows up, piece positioned, state written, "
              "gravity ticked, no crash.")
        return

    print("demo running: arrows move/rotate, Space hard-drop, q quit.")
    while True:
        now = time.perf_counter()
        paused = now < pause_until

        for k in poll_keys():
            if k == "q":
                return
            if game.game_over:
                if k == "r":
                    game = Game()
                    board_seq = 0
                    last_grav = now
                    printed_over = False
                    pause_until = 0.0
                    if game.piece:
                        position_piece(game.piece, origin, bw, bh, piece_hwnd)
                    u32.ShowWindow(piece_hwnd, SW_SHOW)
                continue
            if paused:
                continue
            if k == "left":
                game.move(-1)
            elif k == "right":
                game.move(1)
            elif k == "up":
                game.rotate(True)
            elif k == "down":
                game.soft_drop()
            elif k == "space":
                if game.piece:
                    game.hard_drop()
                    board_seq += 1
                    last_grav = now
                    u32.ShowWindow(piece_hwnd, SW_HIDE)
                    pause_until = now + RESPAWN_DELAY

        if not game.game_over and not paused:
            if now - last_grav >= game.gravity_delay():
                last_grav = now
                if game.tick() == "locked":
                    board_seq += 1
                    u32.ShowWindow(piece_hwnd, SW_HIDE)
                    pause_until = now + RESPAWN_DELAY

        if pause_until and now >= pause_until:
            pause_until = 0.0
            if not game.game_over and game.piece:
                u32.ShowWindow(piece_hwnd, SW_SHOW)

        if game.game_over and not printed_over:
            printed_over = True
            print(f"GAME OVER  score={game.score}  lines={game.lines}  "
                  "(r=restart, q=quit)")

        write_state(board_seq, game)
        if game.piece and not paused and not game.game_over:
            position_piece(game.piece, origin, bw, bh, piece_hwnd)
        time.sleep(0.008)


def main():
    u32.SetProcessDPIAware()
    selftest = "--selftest" in sys.argv
    # A previous run may have left {"quit": true} in the state file; clear it so
    # freshly spawned children don't read a stale quit flag and exit at once.
    if os.path.exists(STATE):
        os.remove(STATE)
    ground_proc = spawn("ground", GROUND_TITLE, GROUND_REPORT)
    piece_proc = spawn("piece", PIECE_TITLE, PIECE_REPORT)
    try:
        gd = parse_report(wait_ready(GROUND_REPORT))
        pd = parse_report(wait_ready(PIECE_REPORT))
        cw, ch = map(int, gd["CELL"].split("x"))
        bw, bh = cal.block_px(cw, ch)
        origin = ast.literal_eval(gd["RECT"])[:2]
        ground_hwnd = u32.FindWindowW(None, GROUND_TITLE)
        piece_hwnd = u32.FindWindowW(None, PIECE_TITLE)
        if not ground_hwnd or not piece_hwnd:
            raise RuntimeError("could not find demo windows by title")
        print(f"cell={cw}x{ch} block={bw}x{bh} ground_origin={origin} "
              f"ground_hwnd={ground_hwnd} piece_hwnd={piece_hwnd}")
        run_game(origin, bw, bh, ground_hwnd, piece_hwnd, selftest=selftest)
    finally:
        write_quit()
        for p in (ground_proc, piece_proc):
            try:
                p.terminate()
            except OSError:
                pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass