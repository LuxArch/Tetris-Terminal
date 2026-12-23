"""Runtime calibration of the terminal ground.

Measures the block pixel size (bw, bh) and the board origin offset from the
terminal's client origin by drawing solid marker cells at known board
corners, capturing the screen with GDI, and matching by color dominance
(the terminal is translucent, so samples are blended with the desktop).

The pitch is measured BETWEEN THE FAR CORNER MARKERS (col 0 vs col 9, top
row vs bottom row) - never from a single block - and snapped to integer
pixels when within ROUND_TOL px. The measured (raw) values are kept in
Calib.raw and reported at startup for comparison.

Modes:
  auto   - fully automatic (preferred).
  manual - arrow-key nudge of a magenta test frame; the offset is saved.
           Fallback when auto cannot lock onto the markers.

Calibration is cached in ground_calib.json together with a signature
(client size, console view, monitor DPI); the master re-calibrates whenever
the signature changes (window resize, Ctrl+scroll font zoom, DPI change).
Moving the terminal does NOT invalidate it - only ClientToScreen is needed.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, asdict

import termwin as tw

HERE = os.path.dirname(os.path.abspath(__file__))
CALIB_FILE = os.path.join(HERE, "ground_calib.json")

CALIB_VERSION = 2  # older caches can hold a wrong geometry
MIN_MATCH = 8    # pixels required to accept a marker
ROUND_TOL = 0.1  # snap cell size to an integer when within this many px


def marker_layout(board_top, board_rows):
    """Marker cells in TERMINAL row coordinates (the board is bottom-
    anchored): (col, row, 256-color index, dominance kind). Pure hues at the
    four board corners; palette indices, theme-independent. Corners are far
    apart, so the pitch is measured across the full board width/height,
    never from a single block."""
    last = board_top + board_rows - 1
    return [
        (0, board_top, 196, "red"),
        (9, board_top, 21, "blue"),
        (0, last, 220, "yellow"),
        (9, last, 46, "green"),
    ]


def dominance(kind, r, g, b):
    if kind == "red":
        return r - max(g, b) > 50
    if kind == "blue":
        return b - max(r, g) > 50
    if kind == "yellow":
        return min(r, g) - b > 50
    if kind == "green":
        return g - max(r, b) > 50
    return False


@dataclass
class Calib:
    mode: str      # "auto" | "manual"
    ox: float      # board origin X, offset from client origin (px)
    oy: float      # board origin Y, offset from client origin (px)
    bw: float      # block width (px) - integer-snapped when within ROUND_TOL
    bh: float      # block height (px) - integer-snapped when within ROUND_TOL
    sig: list      # [cw, ch, cols, rows, dpi_x, dpi_y]
    raw: dict = None  # measured (unsnapped) values, reported at startup


def signature(term_hwnd, conout):
    cx, _cy = tw.client_origin(term_hwnd)
    cw, ch = tw.client_size(term_hwnd)
    cols, rows = tw.console_view(conout)
    dx, dy = tw.monitor_dpi(tw.monitor_of(term_hwnd))
    return [cw, ch, cols, rows, dx, dy]


def load_calib():
    try:
        with open(CALIB_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if d.pop("v", None) != CALIB_VERSION:
            return None
        return Calib(**d)
    except (OSError, ValueError, TypeError):
        return None


def save_calib(c):
    with open(CALIB_FILE, "w", encoding="utf-8") as f:
        json.dump(dict(asdict(c), v=CALIB_VERSION), f)


def estimate_block(conout, cw, ch):
    """Font-independent estimate: cell = client_px / visible_cols_rows,
    block = 2 console cols x 1 console row."""
    cols, rows = tw.console_view(conout)
    if cols > 0 and rows > 0 and cw > 0 and ch > 0:
        return 2.0 * cw / cols, 1.0 * ch / rows
    return None


def _find_markers(pix, base_pix, cw, ch, markers):
    """Locate each marker by scanning the WHOLE capture for its hue.

    No positional guesses (the old single-block estimate mis-sized the
    search box when the pitch was off). Tries both BGRA and RGBA byte
    orders (the terminal is translucent, so matching is by hue dominance,
    not exact color); one pass per order collects all markers at once.
    Returns dict kind -> (x, y), or None if any marker is missing."""
    kinds = [k for *_c, k in markers]
    for swap in (False, True):
        sums = {k: [0, 0, 0] for k in kinds}  # sx, sy, n
        for y in range(ch):
            base = y * cw * 4
            for x in range(cw):
                o = base + x * 4
                if swap:
                    r, g, b = pix[o], pix[o + 1], pix[o + 2]
                else:
                    b, g, r = pix[o], pix[o + 1], pix[o + 2]
                for k in kinds:
                    # count only pixels that the marker itself changed, so
                    # tab icons and other static colors are ignored
                    br, bg_, bb = base_pix[o + 2], base_pix[o + 1], base_pix[o]
                    if swap:
                        br, bb = bb, br
                    if dominance(k, r, g, b) and not dominance(k, br, bg_, bb):
                        s = sums[k]
                        s[0] += x
                        s[1] += y
                        s[2] += 1
        found = {k: (s[0] / s[2], s[1] / s[2])
                 for k, s in sums.items() if s[2] >= MIN_MATCH}
        if len(found) == len(kinds):
            return found
    return None


def _sane(bw, bh, bw0, bh0):
    # a block is 2x1 console cells, so it is close to square; the estimate
    # includes padding and the tab bar, so it is only slightly too large
    return (bw > 3 and bh > 3
            and 0.75 * bw0 <= bw <= 1.15 * bw0
            and 0.65 * bh0 <= bh <= 1.15 * bh0
            and 0.7 <= bh / bw <= 1.4)


def _round_cell(v):
    """Snap a measured cell size to an integer when within ROUND_TOL px."""
    r = round(v)
    return float(r) if abs(v - r) <= ROUND_TOL else v


def fmt_raw(raw):
    if not raw:
        return "n/a"
    return (f"bw_span={raw['bw_span']:.2f} bh_span={raw['bh_span']:.2f} "
            f"bw_width={raw['bw_width']} bh_height={raw['bh_height']} "
            f"ox={raw['ox']:.1f} oy={raw['oy']:.1f} tol={raw['round_tol']}")


def auto_calibrate(conout, term_hwnd, board_top, board_rows, draw_marker, log):
    """Try up to 3 times to lock onto the corner markers. Returns Calib|None.

    Pitch is measured between the FAR corner markers (col 0 vs col 9, top
    row vs bottom row), never from a single block, and snapped to integer
    pixels when within ROUND_TOL. `raw` keeps the measured values."""
    cx, cy = tw.client_origin(term_hwnd)
    cw, ch = tw.client_size(term_hwnd)
    if cw <= 0 or ch <= 0:
        log("auto: terminal has no client area (minimized?)")
        return None
    est = estimate_block(conout, cw, ch)
    if est is None:
        log("auto: cannot estimate cell size")
        return None
    bw0, bh0 = est
    sig = signature(term_hwnd, conout)
    markers = marker_layout(board_top, board_rows)
    for attempt in range(3):
        tw.write_console(conout, "\x1b[0m\x1b[2J")
        time.sleep(0.30)
        try:
            base_pix = tw.capture_screen(cx, cy, cw, ch)
            draw_marker(markers)
            time.sleep(0.30)
            pix = tw.capture_screen(cx, cy, cw, ch)
        except Exception as e:
            log(f"auto attempt {attempt + 1}: capture failed ({e})")
            continue
        m = _find_markers(pix, base_pix, cw, ch, markers)
        if m is None:
            log(f"auto attempt {attempt + 1}: markers not found")
            continue
        span_x = m["blue"][0] - m["red"][0]    # col 9 center - col 0 center
        span_y = m["green"][1] - m["red"][1]   # bottom row - top row
        bw = span_x / 9.0
        bh = span_y / (board_rows - 1)
        ox = m["red"][0] - 0.5 * bw
        oy = m["red"][1] - 0.5 * bh
        if not _sane(bw, bh, bw0, bh0):
            log(f"auto attempt {attempt + 1}: implausible bw={bw:.1f} bh={bh:.1f}")
            continue
        raw = {"bw_span": span_x, "bh_span": span_y,
               "bw_width": _round_cell(bw), "bh_height": _round_cell(bh),
               "ox": ox, "oy": oy, "round_tol": ROUND_TOL,
               "bw0": bw0, "bh0": bh0}
        log(f"auto: bw_span={span_x:.2f} bh_span={span_y:.2f} -> "
            f"bw={bw:.2f}->{_round_cell(bw):g} bh={bh:.2f}->{_round_cell(bh):g} "
            f"origin=({ox:.1f},{oy:.1f})")
        return Calib("auto", ox, oy, _round_cell(bw), _round_cell(bh), sig, raw)
    return None


def manual_calibrate(conout, term_hwnd, board_top, hooks, log):
    """Arrow-key nudge of a magenta 4x4 frame until it covers the board's
    top-left block. hooks: spawn(bw,bh), move(ox,oy), message(text), kill().
    NOTE: the pitch here is the console-font estimate, NOT marker-measured
    (flagged in raw["note"]). Returns Calib|None (None = cancelled)."""
    import msvcrt

    cw, ch = tw.client_size(term_hwnd)
    est = estimate_block(conout, cw, ch)
    if est is None:
        log("manual: cannot estimate cell size")
        return None
    bw0, bh0 = est
    sig = signature(term_hwnd, conout)
    ox = 0.0
    oy = board_top * bh0  # frame starts at the board's top-left cell
    hooks["spawn"](bw0, bh0)
    hooks["move"](ox, oy)
    hooks["message"]("MANUAL CAL: align magenta frame to board top-left | "
                     "arrows nudge (Shift=faster) | Enter save | Esc cancel")
    try:
        while True:
            k = msvcrt.getch()
            if k == b"\r":
                raw = {"bw_span": bw0, "bh_span": bh0,
                       "bw_width": _round_cell(bw0), "bh_height": _round_cell(bh0),
                       "ox": ox, "oy": oy, "round_tol": ROUND_TOL,
                       "bw0": bw0, "bh0": bh0,
                       "note": "manual: pitch from console font estimate"}
                return Calib("manual", ox, oy, _round_cell(bw0),
                             _round_cell(bh0), sig, raw)
            if k == b"\x1b":
                return None
            dx = dy = 0.0
            if k in (b"\xe0", b"\x00"):
                k2 = msvcrt.getch()
                fast = 8.0 if (tw.u32.GetAsyncKeyState(0x10) & 0x8000) else 1.0
                if k2 == b"H":
                    dy = -fast
                elif k2 == b"P":
                    dy = fast
                elif k2 == b"K":
                    dx = -fast
                elif k2 == b"M":
                    dx = fast
            ox += dx
            oy += dy
            hooks["move"](ox, oy)
            hooks["message"](f"MANUAL CAL: offset=({ox:.0f},{oy:.0f}) block={bw0:.0f}x{bh0:.0f} | "
                             f"Enter save | Esc cancel")
    finally:
        hooks["kill"]()