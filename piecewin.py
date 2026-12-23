"""Master-side piece window management: spawn, state, position, kill.

One conhost child per piece window (verified launch pattern from steps 2-3:
conhost.exe + CREATE_NEW_CONSOLE). The master owns window position; the
child owns rendering (color + region) from the shared state file.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import time

import termwin as tw

HERE = os.path.dirname(os.path.abspath(__file__))
CREATE_NEW_CONSOLE = 0x00000010
STARTF_USESHOWWINDOW = 0x00000001
SWP_SHOWNOACTIVATE = 0x0040


def _replace_retry(src, dst, tries=20, delay=0.005):
    """os.replace with WinError 5 retry (child may hold the file open)."""
    for _ in range(tries):
        try:
            os.replace(src, dst)
            return True
        except PermissionError:
            time.sleep(delay)
    return False


class PieceWindow:
    """A borderless conhost piece window. Hidden until place(show=True)."""

    def __init__(self, title, state_path, report_path):
        self.title = title
        self.state_path = state_path
        self.report_path = report_path
        self.hproc = None
        self.hthread = None
        self.pid = None
        self.diag = []  # staged diagnostics, printed by the master

    def spawn(self, timeout=20.0):
        for p in (self.report_path, self.state_path):
            try:
                os.remove(p)
            except OSError:
                pass
        cmdline = " ".join([
            "conhost.exe",
            f'"{sys.executable}"',
            f'"{os.path.join(HERE, "piece_child.py")}"',
            f'"{self.state_path}"',
            f'"{self.report_path}"',
            f'"{self.title}"'])
        t0 = time.perf_counter()
        try:
            self._launch_hidden(cmdline)
        except OSError as e:
            self.diag.append(f"[piece {self.title}] CreateProcessW failed: {e!r}")
            return False
        self.diag.append(f"[piece {self.title}] conhost launched pid={self.pid} "
                         f"in {time.perf_counter() - t0:.2f}s")
        deadline = t0 + timeout
        saw_report = False
        while time.perf_counter() < deadline:
            if self._exited():
                self.diag.append(
                    f"[piece {self.title}] child exited before READY (report "
                    f"{'written, but no READY' if saw_report else 'never written'}); "
                    f"check piece_child_error.log")
                return False
            try:
                with open(self.report_path, encoding="utf-8") as f:
                    txt = f.read()
                saw_report = True
                if "READY" in txt:
                    if "START_VISIBLE=1" in txt:
                        self.diag.append(
                            f"[piece {self.title}] ready in "
                            f"{time.perf_counter() - t0:.2f}s; conhost did NOT "
                            f"honor SW_HIDE at launch (child hid itself)")
                    else:
                        self.diag.append(
                            f"[piece {self.title}] ready in "
                            f"{time.perf_counter() - t0:.2f}s; conhost honored "
                            f"SW_HIDE (started hidden)")
                    return True
            except OSError:
                pass
            time.sleep(0.05)
        alive = not self._exited()
        self.diag.append(
            f"[piece {self.title}] timed out after {timeout}s; child "
            f"{'still alive' if alive else 'exited'}; report "
            f"{'present, but no READY' if saw_report else 'never written'}")
        return False

    def _launch_hidden(self, cmdline):
        """CreateProcessW with STARTF_USESHOWWINDOW + wShowWindow=SW_HIDE.
        Whether conhost honors it is decided by the child (START_VISIBLE in
        the report); if not, the child hides itself as its first step."""
        si = tw.STARTUPINFOW()
        si.cb = ctypes.sizeof(tw.STARTUPINFOW)
        si.dwFlags = STARTF_USESHOWWINDOW
        si.wShowWindow = tw.SW_HIDE
        pi = tw.PROCESS_INFORMATION()
        buf = ctypes.create_unicode_buffer(cmdline)
        if not tw.k32.CreateProcessW(None, buf, None, None, False,
                                     CREATE_NEW_CONSOLE, None, None,
                                     ctypes.byref(si), ctypes.byref(pi)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hproc, self.hthread = pi.hProcess, pi.hThread
        self.pid = pi.dwProcessId

    def _exited(self):
        if self.hproc is None:
            return False
        return tw.k32.WaitForSingleObject(self.hproc, 0) == 0  # WAIT_OBJECT_0

    def _close_handles(self):
        for h in (self.hproc, self.hthread):
            if h:
                tw.k32.CloseHandle(h)
        self.hproc = None
        self.hthread = None

    def hwnd(self):
        return tw.u32.FindWindowW(None, self.title)

    def write_state(self, piece=None, bw=0.0, bh=0.0, quit=False):
        st = {"piece": piece, "bw": bw, "bh": bh, "quit": quit}
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f)
        return _replace_retry(tmp, self.state_path)

    def place(self, x, y, show=True):
        hw = self.hwnd()
        if not hw:
            return False
        # HWND_TOPMOST (no SWP_NOZORDER): raise ABOVE the terminal every time.
        # SWP_NOACTIVATE keeps focus on the terminal; SWP_SHOWNOACTIVATE shows
        # without stealing activation.
        flags = tw.SWP_NOSIZE | tw.SWP_NOACTIVATE
        if show:
            flags |= SWP_SHOWNOACTIVATE
        return bool(tw.u32.SetWindowPos(hw, tw.HWND_TOPMOST, x, y, 0, 0, flags))

    def reassert_topmost(self):
        """Re-raise this window above everything. Conhost/terminal activation
        can demote topmost windows, so the master reasserts periodically."""
        hw = self.hwnd()
        if not hw:
            return False
        flags = tw.SWP_NOMOVE | tw.SWP_NOSIZE | tw.SWP_NOACTIVATE
        return bool(tw.u32.SetWindowPos(hw, tw.HWND_TOPMOST, 0, 0, 0, 0, flags))

    def hide(self):
        hw = self.hwnd()
        if hw:
            tw.u32.ShowWindow(hw, tw.SW_HIDE)

    def show(self):
        """Show at the CURRENT position without moving it; reassert topmost.
        Used around calibration captures: pool windows must not pollute the
        marker capture, and must not be repositioned by the hook."""
        hw = self.hwnd()
        if not hw:
            return False
        tw.u32.ShowWindow(hw, tw.SW_SHOWNOACTIVATE)
        flags = tw.SWP_NOMOVE | tw.SWP_NOSIZE | tw.SWP_NOACTIVATE
        return bool(tw.u32.SetWindowPos(hw, tw.HWND_TOPMOST, 0, 0, 0, 0, flags))

    def kill(self, timeout=2.0):
        self.write_state(quit=True)
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            if self._exited():
                self._close_handles()
                return True
            time.sleep(0.05)
        if self.hproc is not None:
            tw.k32.TerminateProcess(self.hproc, 1)
            time.sleep(0.05)
        self._close_handles()
        return True


class PieceWindowPool:
    """Fixed pool of piece windows, reused by hide/reposition - never spawned
    or closed during play. spawn_all() launches every window ONCE at startup;
    acquire()/release() hand them out (active piece + queue slots + spare).

    All windows: topmost, click-through, no taskbar button, never activated
    (styles are applied by piece_child at startup)."""

    def __init__(self, count=5):
        self.windows = []
        self.free = list(range(count))
        self.diag = []
        for i in range(count):
            self.windows.append(PieceWindow(
                f"TETRIS-POOL-{i}",
                os.path.join(HERE, f"piece_state_{i}.json"),
                os.path.join(HERE, f"piece_report_{i}.txt")))

    def spawn_all(self, timeout=20.0):
        ok = 0
        for i, w in enumerate(self.windows):
            if w.spawn(timeout):
                ok += 1
            else:
                self.free.remove(i)
                self.diag.extend(w.diag)
        self.diag.append(f"[pool] {ok}/{len(self.windows)} windows up")
        return ok

    def acquire(self):
        """A free window, or None if the pool is exhausted."""
        if not self.free:
            return None
        return self.windows[self.free.pop(0)]

    def release(self, w):
        """Hide a window and return it to the free list (idempotent)."""
        if w is None:
            return
        w.hide()
        i = self.windows.index(w)
        if i not in self.free:
            self.free.append(i)

    def release_all(self):
        for w in self.windows:
            self.release(w)

    def kill_all(self):
        for w in self.windows:
            try:
                w.kill()
            except Exception:
                pass