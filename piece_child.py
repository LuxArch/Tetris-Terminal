"""Piece child process: one borderless conhost window per falling piece.

Launched by game.py via conhost.exe (verified pattern from steps 2-3). The
child is a dumb renderer: it reads the shared state file and draws.

  - Window is sized to a 4x4 BLOCK bounding box at the MEASURED (bw, bh)
    pixel size passed in the state file (never assumed, never hardcoded).
  - The whole console buffer is painted with the piece color; SetWindowRgn
    (union of block rects) defines the tetromino silhouette.
  - Styles: WS_EX_TOPMOST, WS_EX_LAYERED|WS_EX_TRANSPARENT (click-through),
    WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE. It stays hidden until the master
    positions it, then the master shows it.
  - kind "CAL" draws the manual-calibration outline (magenta 4x4 frame).

Usage:  python piece_child.py <state_file> <report_file> <title>
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback

import termwin as tw
import calibration as cal

HERE = os.path.dirname(os.path.abspath(__file__))

# 256-color background per piece; the ground renderer uses the same indices.
BG = {"I": 51, "O": 220, "T": 201, "S": 46, "Z": 196, "J": 27, "L": 255,
      "CAL": 201}


def fill_console(h, cols, rows, color_idx):
    """Paint every buffer cell with a 256-color background (spaces, no glyphs)."""
    out = ["\x1b[?25l", "\x1b[H", f"\x1b[48;5;{color_idx}m"]
    row = " " * cols
    for r in range(1, rows + 1):
        out.append(f"\x1b[{r};1H{row}")
    out.append("\x1b[0m")
    tw.write_console(h, "".join(out))


def region_for(kind, rot, bw, bh):
    """HRGN for the piece silhouette (or the CAL frame), in window pixels."""
    gdi = tw.gdi
    rgn = gdi.CreateRectRgn(0, 0, 0, 0)
    if kind == "CAL":
        cells = [(x, y) for x in range(4) for y in range(4)
                 if x in (0, 3) or y in (0, 3)]
    else:
        cells = cal.PIECE_BLOCKS[kind][rot % 4]
    # Shared-edge grid: block i spans [xs[i], xs[i+1]) with xs = round(i*bw).
    # Adjacent blocks reuse the exact same edge value, so rounding can never
    # open a seam or overlap between blocks.
    xs = [round(i * bw) for i in range(5)]
    ys = [round(i * bh) for i in range(5)]
    for lx, ly in cells:
        r = gdi.CreateRectRgn(xs[lx], ys[ly], xs[lx + 1], ys[ly + 1])
        gdi.CombineRgn(rgn, rgn, r, 2)  # RGN_OR
        gdi.DeleteObject(r)
    return rgn


def main():
    state_path, report_path, title = sys.argv[1:4]
    os.system("")  # enable VT in this console
    h = tw.open_conout()
    tw.write_console(h, "\x1b[?25l")
    tw.k32.SetConsoleTitleW(title)
    hw = None
    deadline = time.perf_counter() + 15.0
    while time.perf_counter() < deadline:
        hw = tw.u32.FindWindowW(None, title)
        if hw:
            break
        time.sleep(0.05)
    if not hw:
        raise RuntimeError(f"window {title!r} not found")

    # FIRST step: hide ourselves BEFORE any sizing or styling. Whether the
    # master's STARTF_USESHOWWINDOW/SW_HIDE launch flag was honored by
    # conhost is reported via IsWindowVisible + START_VISIBLE in the report;
    # if it was NOT honored, the window flashes until this line runs.
    start_visible = bool(tw.u32.IsWindowVisible(hw))
    tw.u32.ShowWindow(hw, tw.SW_HIDE)  # master positions before showing

    # Borderless + styles (verified strip_frame from step 2, plus the
    # requested topmost / click-through / tool / no-activate styles).
    style = tw.u32.GetWindowLongW(hw, tw.GWL_STYLE)
    style &= ~(0x00C00000 | 0x00040000 | 0x00080000 | 0x00020000 | 0x00010000)
    tw.u32.SetWindowLongW(hw, tw.GWL_STYLE, style)
    ex = tw.u32.GetWindowLongW(hw, tw.GWL_EXSTYLE)
    ex |= tw.WS_EX_TOPMOST | tw.WS_EX_LAYERED | tw.WS_EX_TRANSPARENT \
        | tw.WS_EX_TOOLWINDOW | tw.WS_EX_NOACTIVATE
    tw.u32.SetWindowLongW(hw, tw.GWL_EXSTYLE, ex)
    tw.u32.ShowScrollBar(hw, tw.SB_VERT, False)
    # (the window is already hidden - handled as the first step above)

    cw, ch = cal.read_cell(int(h))

    # Report READY as soon as the window is up, BEFORE waiting for state.
    # The master writes state only after seeing READY (demo_child.py does the
    # same); gating READY on state arrival deadlocks the handshake.
    l, t, r, b = tw.window_rect(hw)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"CELL={cw}x{ch}\nRECT=({l},{t},{r},{b})\n"
                f"START_VISIBLE={1 if start_visible else 0}\nWIN=-1x-1\nREADY\n")

    last_repaint_key = None
    last_size_key = None
    reported = True  # initial report written; re-written on geometry change
    while True:
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError):
            time.sleep(0.016)
            continue
        if st.get("quit"):
            break
        p = st.get("piece")
        bw, bh = float(st.get("bw", 0)), float(st.get("bh", 0))
        if not p or bw <= 0 or bh <= 0:
            time.sleep(0.008)
            continue

        key = (p["kind"], p.get("rot", 0))
        # Window size from the same rounded edge grid region_for uses
        # (round(4*bw) == xs[4]): 4x4 block box + 17px scrollbar gutter.
        win_w = round(4 * bw) + 17
        win_h = round(4 * bh)
        cols = max(1, -(-win_w // cw))   # ceil
        rows = max(1, -(-win_h // ch))
        size_key = (cols, rows, win_w, win_h)
        if size_key != last_size_key:
            tw.k32.SetConsoleScreenBufferSize(h, tw.COORD(cols, rows))
            # NOACTIVATE only - never SHOWNOACTIVATE here, or the hidden
            # window would flash visible at (0,0) before the master places it.
            tw.u32.SetWindowPos(hw, None, 0, 0, win_w, win_h,
                                0x0010 | 0x0004)  # NOACTIVATE|NOZORDER
            last_size_key = size_key
            reported = False  # geometry changed -> re-report

        repaint_key = (key, size_key)
        if repaint_key != last_repaint_key:
            fill_console(h, cols, rows, BG.get(p["kind"], 255))
            rgn = region_for(p["kind"], p.get("rot", 0), bw, bh)
            tw.u32.SetWindowRgn(hw, rgn, True)
            last_repaint_key = repaint_key

        if not reported:
            l, t, r, b = tw.window_rect(hw)
            with open(report_path, "w", encoding="utf-8") as f:
                f.write(f"CELL={cw}x{ch}\nRECT=({l},{t},{r},{b})\n"
                        f"WIN={win_w}x{win_h}\nREADY\n")
            reported = True
        time.sleep(0.008)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        tb = traceback.format_exc()
        try:
            with open(os.path.join(HERE, "piece_child_error.log"), "w",
                      encoding="utf-8") as f:
                f.write(tb)
        except OSError:
            pass
        print("CHILD STARTUP FAILED - traceback also in piece_child_error.log")
        print(tb)
        try:
            import msvcrt
            print("Press any key to close this window...")
            msvcrt.getch()  # keep-open for diagnosis; remove once startup is fixed
        except Exception:
            pass
        sys.exit(1)