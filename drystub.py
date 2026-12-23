"""Sandbox dry-run stubs for game.py --dry-run.

install() replaces every Win32/console/piece-window call with a fake so the
full startup sequence and the frame loop can run headlessly (no real terminal,
no real conhost windows). The goal is to catch TYPE mismatches (tuple vs
scalar, None returns, argument order) before a real Windows run.

What stays REAL:
  - game_core (the game logic and Snapshot)
  - ground_render.draw / draw_markers (they write to the stubbed conout, so
    the VT frame building is exercised)
  - groundcal's marker_layout / fmt_raw / Calib (pure data)
What is FAKED:
  - termwin (HWND, rects, origin, DPI, capture, key state)
  - groundcal.signature / load_calib / save_calib / estimate_block /
    auto_calibrate / manual_calibrate (auto returns a fixed plausible Calib)
  - piecewin.PieceWindow.spawn / write_state / place / hide / kill / hwnd
  - time.perf_counter (advances a fake clock) and time.sleep (no-op)
"""
from __future__ import annotations

import time as _time

import termwin as tw
import groundcal as gc
import piecewin as pw

# ---- fake geometry (a plausible Windows Terminal client) ----
FAKE_HWND = 0x1234
FAKE_CONOUT = 0xABCD
COLS, ROWS = 100, 30          # visible console view
CLIENT_W, CLIENT_H = 1000, 600
WIN_RECT = (100, 200, 1100, 800)     # left, top, right, bottom
CLIENT_ORIGIN = (108, 248)           # inside WIN_RECT
WORKAREA = (0, 40, 1920, 1040)
_DPI = (96, 96)
_SIG = [CLIENT_W, CLIENT_H, COLS, ROWS, _DPI[0], _DPI[1]]

# fake clock: each perf_counter() call advances this many seconds, so the
# gravity accumulator (gravity_delay ~0.8 s at level 1) actually ticks and
# pieces lock within a few hundred frames.
_CLOCK_STEP = 0.5
_clock = {"t": 0.0}


def _fake_perf():
    _clock["t"] += _CLOCK_STEP
    return _clock["t"]


def _fake_key_state(vk):
    """GetAsyncKeyState stand-in: always 'up' (no scripted input)."""
    return 0


def _fake_auto_calibrate(conout, term_hwnd, board_top, board_rows, draw_marker, log):
    """Return a fixed, plausible Calib instead of scanning a real capture.
    Still calls draw_marker(marker_layout(...)) so the marker path runs."""
    draw_marker(gc.marker_layout(board_top, board_rows))
    bw = 2.0 * CLIENT_W / COLS          # 20.0
    bh = 1.0 * CLIENT_H / ROWS          # 20.0
    ox = 8.0
    oy = board_top * bh
    raw = {"bw_span": bw * 9.0, "bh_span": bh * (board_rows - 1),
           "bw_width": bw, "bh_height": bh, "ox": ox, "oy": oy,
           "round_tol": gc.ROUND_TOL, "note": "dry-run"}
    return gc.Calib("auto", ox, oy, bw, bh, list(_SIG), raw)


def install():
    # ---- termwin ----
    tw.set_dpi_awareness = lambda: "dry-run"
    tw.open_conout = lambda: FAKE_CONOUT
    tw.write_console = lambda h, text: None
    tw.console_size = lambda h: (COLS, ROWS)
    tw.console_view = lambda h: (COLS, ROWS)
    tw.enable_vt = lambda h: None
    tw.window_class = lambda hwnd: "CASCADIA_HOSTING_WINDOW_CLASS"
    tw.window_title = lambda hwnd: "Dry Terminal"
    tw.find_terminal_hwnd = lambda: (FAKE_HWND, "dry-run stub")
    tw.client_origin = lambda hwnd: CLIENT_ORIGIN
    tw.client_size = lambda hwnd: (CLIENT_W, CLIENT_H)
    tw.window_rect = lambda hwnd: WIN_RECT
    tw.foreground_hwnd = lambda: FAKE_HWND
    tw.monitor_of = lambda hwnd: 0x999
    tw.monitor_workarea = lambda m: WORKAREA
    tw.monitor_dpi = lambda m: _DPI
    tw.virtual_screen = lambda: (0, 0, 1920, 1080)
    tw.capture_screen = lambda x, y, w, h: bytes(w * h * 4)
    tw.u32.GetAsyncKeyState = _fake_key_state

    # ---- groundcal ----
    gc.signature = lambda term_hwnd, conout: list(_SIG)
    gc.load_calib = lambda: None
    gc.save_calib = lambda c: None
    gc.estimate_block = lambda conout, cw, ch: (2.0 * cw / COLS, 1.0 * ch / ROWS)
    gc.auto_calibrate = _fake_auto_calibrate
    gc.manual_calibrate = lambda conout, term_hwnd, board_top, hooks, log: None

    # ---- piecewin: no real windows, no file/state I/O ----
    pw.PieceWindow.spawn = lambda self, timeout=20.0: True
    pw.PieceWindow.write_state = lambda self, piece=None, bw=0.0, bh=0.0, quit=False: True
    pw.PieceWindow.place = lambda self, x, y, show=True: True
    pw.PieceWindow.reassert_topmost = lambda self: True
    pw.PieceWindow.hide = lambda self: True
    pw.PieceWindow.kill = lambda self, timeout=2.0: True
    pw.PieceWindow.hwnd = lambda self: FAKE_HWND + 1

    # ---- mouse input + sound ----
    import coninput
    import sound
    coninput.ConsoleInput.__init__ = lambda self: None
    coninput.ConsoleInput.poll = lambda self: []
    coninput.ConsoleInput.close = lambda self: None
    sound.Sound.__init__ = lambda self: setattr(self, "ok", False)
    sound.Sound.toggle_mute = lambda self: None

    # ---- time ----
    _time.perf_counter = _fake_perf
    _time.sleep = lambda s: None