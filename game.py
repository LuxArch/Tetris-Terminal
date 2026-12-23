"""Master orchestrator: real Windows Terminal ground + pooled conhost piece windows.

Design (per spec):
  - The terminal draws ONLY locked cells + HUD - never the active piece.
  - The active piece is a borderless window. On lock, the locked cells are
    drawn + flushed first, and the piece window is hidden at the END of that
    frame (no blank flash).
  - Upcoming pieces are REAL windows queued above the terminal (queue of 3),
    not a text NEXT panel. HOLD stays a text panel.
  - A fixed pool of piece windows is reused by hide/reposition - never spawned
    or closed during play.
  - All debug output goes to the console BEFORE the alt screen / AFTER it and
    to game_debug.log - never over the HUD during play (log() suppresses the
    console print while the alt screen is active).

Usage: python game.py [--fall N] [--max-rows N]
"""
from __future__ import annotations

import os
import sys
import time
import traceback

import termwin as tw
import ground_render as gr
import groundcal as gc
import piecewin as pw
import game_core as core
import coninput
import sound

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(HERE, "game_debug.log")
FALL_SPEED = 25.0     # rows/sec: fast descent AND queue catch-up speed
POOL_SIZE = 2         # active piece + 1 spare (NEXT is drawn in the HUD)

KEYS = {  # play.tetris.com layout, plus R/Q/M for the terminal version
    "left":    (0x25,),
    "right":   (0x27,),
    "down":    (0x28,),
    "cw":      (0x26, 0x58),        # Up, X
    "ccw":     (0x5A,),             # Z
    "hard":    (0x20,),             # Space
    "hold":    (0x43, 0x10),        # C, Shift
    "pause":   (0x1B, 0x50),        # Esc, P
    "mute":    (0x4D,),
    "restart": (0x52,),
    "quit":    (0x51,),
}
DAS, ARR, SOFT_ARR = 0.167, 0.033, 0.05  # key auto-repeat (seconds)
_last = {}


def poll(action):
    """Edge-triggered key check."""
    down = any(tw.u32.GetAsyncKeyState(v) & 0x8000 for v in KEYS[action])
    prev = _last.get(action, False)
    _last[action] = down
    return down and not prev


_logs = []
_in_alt = False
_FRAME_LIMIT = None  # dry-run frame cap; None = unlimited
_DRY = False
_LOCKS = 0            # lock counter (reported by the dry-run banner)


def log(msg):
    """Console print is suppressed while the alt screen is active, so debug can
    never scribble over the HUD. Always appended to game_debug.log."""
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    _logs.append(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    if not _in_alt:
        print(line, flush=True)


_RENDS = []
_IO = []  # sound and mouse objects to close on exit
_POOLS = []


def cleanup_all():
    global _in_alt
    for obj in _IO:
        try:
            obj.close()
        except Exception:
            pass
    _IO.clear()
    for rend in _RENDS:
        try:
            rend.leave()
        except Exception:
            pass
    _RENDS.clear()
    for pool in _POOLS:
        try:
            pool.kill_all()
        except Exception:
            pass
    _POOLS.clear()
    _in_alt = False


def _manual(rend, term_hwnd, conout, board_top):
    """Arrow-key manual calibration fallback. board_top = terminal row of the
    board's top. Returns Calib|None."""
    hooks = {}

    def spawn(bw, bh):
        w = pw.PieceWindow("TETRIS-CAL-1",
                           os.path.join(HERE, "piece_state_cal.json"),
                           os.path.join(HERE, "piece_report_cal.txt"))
        if not w.spawn(15.0):
            log("manual: calibration window failed to start")
            return
        w.write_state({"kind": "CAL", "rot": 0}, bw, bh)
        hooks["win"] = w

    def move(ox, oy):
        w = hooks.get("win")
        if w is None:
            return
        cx, cy = tw.client_origin(term_hwnd)
        w.place(round(cx + ox), round(cy + oy), show=True)

    hooks["spawn"] = spawn
    hooks["move"] = move
    hooks["message"] = lambda t: rend.draw_message(t)
    hooks["kill"] = lambda: hooks["win"].kill() if hooks.get("win") else None
    cal = gc.manual_calibrate(conout, term_hwnd, board_top, hooks, log)
    if cal is not None:
        gc.save_calib(cal)
    return cal


def main():
    global _in_alt, _FRAME_LIMIT, _DRY

    # ---- argv ----
    fall_speed = FALL_SPEED
    max_rows_req = None
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        try:
            if args[i] == "--fall":
                fall_speed = float(args[i + 1]); i += 2
            elif args[i] == "--max-rows":
                max_rows_req = int(args[i + 1]); i += 2
            else:
                i += 1
        except (ValueError, IndexError):
            i += 1

    if "--dry-run" in args:
        import drystub
        drystub.install()
        _DRY = True
        _FRAME_LIMIT = 800
        log("DRY-RUN: Win32/console/piece windows stubbed")

    tw.set_dpi_awareness()
    conout = tw.open_conout()

    try:
        term_hwnd, how = tw.find_terminal_hwnd()
    except RuntimeError as e:
        log(f"FATAL: {e}")
        return
    log(f"terminal hwnd=0x{term_hwnd:x} class={tw.window_class(term_hwnd)!r} ({how})")

    cols, rows = tw.console_view(conout)
    cw, ch = tw.client_size(term_hwnd)
    if cols < gr.MIN_COLS or rows < gr.MIN_ROWS:
        log(f"FATAL: terminal too small: need {gr.MIN_COLS}x{gr.MIN_ROWS}, got {cols}x{rows}")
        return

    board_rows = rows if not max_rows_req else min(rows, max(gr.MIN_ROWS, max_rows_req))
    board_top = rows - board_rows  # terminal row (0-based) of the board top

    rend = gr.GroundRenderer(conout)
    _RENDS.append(rend)
    pool = pw.PieceWindowPool(POOL_SIZE)
    _POOLS.append(pool)

    # ---- spawn the pool ONCE (windows come up hidden) ----
    n_up = pool.spawn_all()
    for d in pool.diag:
        log(d)
    if n_up == 0:
        log("FATAL: no piece windows could start - check piece_child_error.log")
        return

    # ---- geometry / calibration (BEFORE the alt screen, so it is visible) ----
    term_rect = tw.window_rect(term_hwnd)
    work = tw.monitor_workarea(tw.monitor_of(term_hwnd))
    work_top = work[1]
    room_above = term_rect[1] - work_top
    log(f"room above terminal={room_above}px (queue is visual-only, no gating)")

    sig = gc.signature(term_hwnd, conout)
    calib = gc.load_calib()
    if calib is None or calib.sig != sig:
        log("calibrating...")
        calib = gc.auto_calibrate(conout, term_hwnd, board_top, board_rows,
                                  rend.draw_markers, log)
        if calib is None:
            calib = _manual(rend, term_hwnd, conout, board_top)
        if calib is None:
            log("FATAL: calibration failed")
            return
        gc.save_calib(calib)
    log(f"calibration in use: mode={calib.mode} bw={calib.bw:g} bh={calib.bh:g} "
        f"origin=({calib.ox:.1f},{calib.oy:.1f}) raw={gc.fmt_raw(calib.raw)}")

    # clear the normal screen so calibration markers do not linger, then enter
    tw.write_console(conout, "\x1b[2J\x1b[H")
    rend.enter()
    _in_alt = True

    # ---- game state + window-management closures ----
    spawn_above = max(1, int((term_rect[1] + calib.oy - work_top) // max(1.0, calib.bh)))
    game = core.Game(spawn_above=spawn_above, rows=board_rows)
    state_keys = {}
    active_win = None
    hide_later = None
    resize_blocked = False
    paused = False
    auto_paused = False
    focus_lost = False
    last_fg = None
    last_z = 0.0
    last_sig = sig
    acc = 0.0
    prev_t = time.perf_counter()
    _frames = 0

    def place_active():
        p = game.piece
        if p is None or active_win is None:
            return
        key = (p.kind, p.rot, calib.bw, calib.bh)
        if state_keys.get(active_win.title) != key:
            active_win.write_state({"kind": p.kind, "rot": p.rot}, calib.bw, calib.bh)
            state_keys[active_win.title] = key
        cx, cy = tw.client_origin(term_hwnd)
        active_win.place(round(cx + calib.ox + p.x * calib.bw),
                         round(cy + calib.oy + p.y * calib.bh), show=True)

    def hide_all_windows():
        if active_win is not None:
            active_win.hide()

    def reassert_all():
        """Re-raise the piece window above the terminal."""
        if not focus_lost and active_win is not None:
            active_win.reassert_topmost()

    def lock_event():
        """The old window is hidden after the locked cells are drawn."""
        global _LOCKS
        nonlocal active_win, hide_later
        hide_later = active_win
        _LOCKS += 1
        log(f"lock #{_LOCKS}")
        active_win = None if game.game_over else pool.acquire()

    def setup_windows():
        nonlocal active_win
        pool.release_all()
        state_keys.clear()
        active_win = pool.acquire()

    def handle_resize():
        nonlocal calib, board_rows, board_top, resize_blocked
        cols2, rows2 = tw.console_view(conout)
        if cols2 < gr.MIN_COLS or rows2 < gr.MIN_ROWS:
            resize_blocked = True
            return
        target = rows2 if not max_rows_req else min(rows2, max(gr.MIN_ROWS, max_rows_req))
        cur = len(game.board)
        if target > cur:
            game.grow(target - cur)
            resize_blocked = False
        elif target < cur:
            if game.shrink(cur - target):
                resize_blocked = False
            else:
                resize_blocked = True
                return
        hide_all_windows()  # keep the piece window off the markers
        board_rows = len(game.board)
        board_top = rows2 - board_rows
        new_calib = gc.auto_calibrate(conout, term_hwnd, board_top, board_rows,
                                      rend.draw_markers, log)
        if new_calib is None:
            log("recalibration failed; keeping previous calibration")
            return
        calib = new_calib
        gc.save_calib(calib)
        log(f"recalibrated: bw={calib.bw:g} bh={calib.bh:g} raw={gc.fmt_raw(calib.raw)}")

    snd = sound.Sound()
    mouse = coninput.ConsoleInput()
    _IO.extend((snd, mouse))
    repeat_at = {}        # action -> time of its next auto-repeat
    pointer = None        # board cell (col, row) under the mouse
    wheel_rot = None      # rotation picked with the wheel, until moved
    ignore_click_until = 0.0

    def move(dx):
        if game.move(dx):
            snd.play("move")
            return True
        return False

    def rotate(cw):
        game.aim = None
        if game.rotate(cw):
            snd.play("rotate")

    def hold():
        if game.hold():
            snd.play("hold")

    setup_windows()

    # ---- main loop ----
    try:
        while True:
            _frames += 1
            if _FRAME_LIMIT is not None and _frames > _FRAME_LIMIT:
                log(f"dry-run: frame limit {_FRAME_LIMIT} reached, exiting cleanly")
                break
            now = time.perf_counter()
            dt = now - prev_t
            prev_t = now

            # ---- focus tracking + z-order reassertion ----
            fg = tw.foreground_hwnd()
            if fg != last_fg:
                last_fg = fg
                if fg != term_hwnd:
                    if not focus_lost:
                        focus_lost = True
                        if not paused:
                            paused = True
                            auto_paused = True
                        hide_all_windows()
                else:
                    if focus_lost:
                        focus_lost = False
                        # the click that focused us must not drop a piece
                        ignore_click_until = now + 0.25
                        place_active()
                        if auto_paused:
                            auto_paused = False
                            paused = False
                    reassert_all()
            if now - last_z >= 0.25:
                last_z = now
                reassert_all()

            def pressed(action):
                # keys are global: ignore them unless the terminal is focused
                hit = poll(action)
                return hit and fg == term_hwnd

            def repeating(action, interval, delay):
                """True on press, then repeatedly while the key is held."""
                if pressed(action):
                    repeat_at[action] = now + delay
                    return True
                if fg == term_hwnd and _last.get(action) \
                        and now >= repeat_at.get(action, now + 1):
                    repeat_at[action] = now + interval
                    return True
                return False

            events = mouse.poll()  # always drain, even while paused

            if pressed("quit"):
                break

            sig_now = gc.signature(term_hwnd, conout)
            if sig_now != last_sig:
                last_sig = sig_now
                handle_resize()

            if resize_blocked:
                snd.music(False)
                mouse.poll()
                rend.draw(game.snapshot(), "TERMINAL TOO SMALL - enlarge terminal",
                          tw.console_view(conout)[1])
                time.sleep(0.05)
                continue

            if pressed("restart"):
                game = core.Game(spawn_above=spawn_above, rows=len(game.board))
                paused = False
                auto_paused = False
                acc = 0.0
                pointer = wheel_rot = None
                setup_windows()

            if pressed("pause"):
                paused = not paused
                snd.play("pause")
            if pressed("mute"):
                snd.toggle_mute()

            locked = False
            if not game.game_over and not paused:
                lines, level = game.lines, game.level
                if fg == term_hwnd:
                    keys = []
                    if repeating("left", ARR, DAS):
                        keys.append("left")
                        move(-1)
                    if repeating("right", ARR, DAS):
                        keys.append("right")
                        move(1)
                    if repeating("down", SOFT_ARR, SOFT_ARR):
                        keys.append("down")
                        game.soft_drop()
                    if pressed("cw"):
                        keys.append("cw")
                        rotate(True)
                    if pressed("ccw"):
                        keys.append("ccw")
                        rotate(False)
                    if keys:  # keyboard takes over until the mouse moves
                        pointer = wheel_rot = None
                    drop = pressed("hard")
                    if pressed("hold"):
                        hold()
                    click = False
                    for kind, a, b in events:
                        if kind == "wheel":
                            rotate(a < 0)  # wheel down = clockwise
                            if pointer is not None and game.piece is not None:
                                wheel_rot = game.piece.rot
                            continue
                        cell = (a // 2, b - board_top)
                        on_board = 0 <= a < 2 * core.BOARD_W and cell[1] >= 0
                        if kind == "move" and on_board:
                            if cell != pointer:
                                pointer, wheel_rot = cell, None
                        elif now >= ignore_click_until:
                            if kind == "left":
                                click = True
                                if on_board:
                                    pointer = cell
                            elif kind == "right":
                                hold()
                                wheel_rot = None
                    before = game.piece and game.piece.rot
                    if pointer is not None:
                        game.aim_at(*pointer, rot=wheel_rot)
                    else:
                        game.aim = None
                    if game.piece is not None and game.piece.rot != before:
                        snd.play("rotate")
                    if (drop or click) and game.piece is not None:
                        if game.aim is not None:
                            game.drop_to_aim()
                        else:
                            game.hard_drop()
                        wheel_rot = None
                        snd.play("drop")
                        locked = True

                if not locked and game.piece is not None:
                    p = game.piece
                    fast = all(y < 0 for _, y in p.cells())
                    interval = 1.0 / fall_speed if fast else game.gravity_delay()
                    acc += dt
                    while acc >= interval and game.piece is not None:
                        acc -= interval
                        if game.tick() == "locked":
                            locked = True
                            snd.play("lock")
                            break

            if locked:
                acc = 0.0  # the new piece starts with a fresh gravity timer
                wheel_rot = None
                if game.game_over:
                    snd.play("over")
                elif game.level > level:
                    snd.play("level")
                elif game.lines > lines:
                    snd.play("tetris" if game.lines - lines == 4 else "clear")
                lock_event()

            if game.game_over:
                status = "GAME OVER - press R to restart"
            elif paused:
                status = "PAUSED"
            else:
                status = ""

            snd.music(not paused and not game.game_over)
            if not focus_lost:  # otherwise hidden windows get re-shown
                place_active()
            rend.draw(game.snapshot(), status, tw.console_view(conout)[1])

            # hide the previous active window AFTER the locked cells are flushed
            if hide_later is not None:
                pool.release(hide_later)
                hide_later = None

            time.sleep(0.008)
    finally:
        cleanup_all()
        _in_alt = False
        log("game exited")


if __name__ == "__main__":
    try:
        main()
        if _DRY:
            print(f"DRY-RUN OK: startup + frame loop ran clean, exited normally "
                  f"(locks={_LOCKS})", flush=True)
    except Exception:
        cleanup_all()
        print(traceback.format_exc(), flush=True)