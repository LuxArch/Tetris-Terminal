"""Mouse input from the console input buffer (move, clicks, wheel).

Coordinates arrive as console cells, so no pixel calibration is involved.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt

import termwin as tw

ENABLE_MOUSE_INPUT = 0x0010
ENABLE_QUICK_EDIT = 0x0040
ENABLE_EXTENDED_FLAGS = 0x0080
ENABLE_VT_INPUT = 0x0200
MOUSE_EVENT = 0x0002
MOVED, WHEEL = 0x0001, 0x0004


class MOUSE(ctypes.Structure):
    _fields_ = [("pos", tw.COORD), ("buttons", wt.DWORD),
                ("ctrl", wt.DWORD), ("flags", wt.DWORD)]


class RECORD(ctypes.Structure):
    # the event union is 16 bytes; MOUSE is the only member read here
    _fields_ = [("type", wt.WORD), ("mouse", MOUSE)]


class ConsoleInput:
    def __init__(self):
        self.h = tw.k32.CreateFileW("CONIN$", tw.GENERIC_READ | tw.GENERIC_WRITE,
                                    3, None, tw.OPEN_EXISTING, 0, None)
        self.old = wt.DWORD()
        tw.k32.GetConsoleMode(wt.HANDLE(self.h), ctypes.byref(self.old))
        mode = self.old.value | ENABLE_MOUSE_INPUT | ENABLE_EXTENDED_FLAGS
        mode &= ~(ENABLE_QUICK_EDIT | ENABLE_VT_INPUT)
        tw.k32.SetConsoleMode(wt.HANDLE(self.h), mode)
        self.buttons = 0

    def poll(self):
        """Pending events: ('move', col, row), ('left'|'right', col, row),
        ('wheel', +1 up / -1 down, 0). Key events are drained and ignored."""
        events = []
        count = wt.DWORD()
        tw.k32.GetNumberOfConsoleInputEvents(wt.HANDLE(self.h),
                                             ctypes.byref(count))
        for _ in range(count.value):
            rec, read = RECORD(), wt.DWORD()
            if not tw.k32.ReadConsoleInputW(wt.HANDLE(self.h), ctypes.byref(rec),
                                            1, ctypes.byref(read)):
                break
            if rec.type != MOUSE_EVENT:
                continue
            m = rec.mouse
            if m.flags & WHEEL:
                up = not (m.buttons & 0x80000000)
                events.append(("wheel", 1 if up else -1, 0))
                continue
            if m.flags & MOVED:
                events.append(("move", m.pos.X, m.pos.Y))
            else:
                pressed = m.buttons & ~self.buttons
                if pressed & 1:
                    events.append(("left", m.pos.X, m.pos.Y))
                if pressed & 2:
                    events.append(("right", m.pos.X, m.pos.Y))
            self.buttons = m.buttons & 3
        return events

    def close(self):
        tw.k32.SetConsoleMode(wt.HANDLE(self.h), self.old.value)
